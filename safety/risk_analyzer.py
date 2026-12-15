"""Phase 6: LLM 위험 분석기 (FR-01)"""

import asyncio
import time
import json
from typing import Dict, List, Optional, Any
from dataclasses import dataclass

import numpy as np

from .config import get_safety_config, SafetyGateConfig
from .models import (
    RiskAnalysis, RiskScenario, RiskScenarioName, RecommendedAction,
)
from deception.models import DeceptionCommand, ThreatAssessment, LinkQuality
from dive.trajectory.models import VehicleState
from .prompts import (
    SYSTEM_PROMPT, build_user_prompt, TOOLS, TOOL_CHOICE, ANALYZE_RISKS_FUNCTION,
    get_prompt_version
)
from .fallback_risk import FallbackRiskModel, FallbackRiskInput
from .safety_logger import SafetyLogger, get_safety_logger


@dataclass
class RiskAnalyzerInput:
    """위험 분석기 입력 데이터"""
    vehicle_state: VehicleState
    deception_command: Optional[DeceptionCommand]
    threat_assessment: Optional[ThreatAssessment]
    apf_vo_status: Dict[str, Any]  # SafetyStatus 등
    link_quality: LinkQuality
    llm_timeout_count: int = 0
    fallback_active: bool = False


class RiskAnalyzer:
    """
    LLM 위험 분석기 (FR-01) - 2Hz 비동기 실행
    
    기능:
    - 구조화된 프롬프트로 LLM 호출 (Function Calling 강제)
    - 위험 시나리오 열거, 확률/심각도/완화방안 산출
    - JSON 스키마 강제 출력 (Pydantic 검증)
    - 200ms 타임아웃, 폴백 자동 전환
    - 결정론적 시드 관리
    """
    
    def __init__(self, config: SafetyGateConfig = None):
        self.config = config or get_safety_config()
        self.analyzer_config = self.config  # SafetyGateConfig 직접 사용
        self.llm_config = self.config.llm
        
        # 폴백 모델
        self.fallback_model = FallbackRiskModel(self.config)
        
        # LLM 클라이언트
        self._llm_client = None
        self._init_llm_client()
        
        # 상태
        self.latest_analysis: Optional[RiskAnalysis] = None
        self.running = False
        self.task: Optional[asyncio.Task] = None
        
        # 결정론성
        self._rng_seed = self.config.determinism.risk_analyzer_seed_base
        self._mission_seed = self._rng_seed
        
        # 통계
        self.stats = {
            'total_cycles': 0,
            'llm_calls': 0,
            'llm_success': 0,
            'llm_timeouts': 0,
            'llm_errors': 0,
            'fallback_used': 0,
            'avg_latency_ms': 0.0,
        }
        
        # 연속 타임아웃 카운터
        self._consecutive_timeouts = 0
        
        # 캐시된 입력
        self._cached_input: Optional[RiskAnalyzerInput] = None
        
        # 로거
        self.logger: Optional[SafetyLogger] = None
    
    def _init_llm_client(self):
        """OpenRouter 클라이언트 초기화"""
        try:
            from openai import AsyncOpenAI
            api_key = self.llm_config.get_api_key()
            self._llm_client = AsyncOpenAI(
                api_key=api_key,
                base_url=self.llm_config.base_url,
                timeout=self.config.llm_timeout_ms / 1000.0,
            )
        except ImportError:
            print("Warning: openai package not installed, LLM calls will fail")
            self._llm_client = None
        except Exception as e:
            print(f"Warning: LLM client init failed: {e}")
            self._llm_client = None
    
    def set_mission_id(self, mission_id: str):
        """미션 ID 설정 (시드 파생용)"""
        import hashlib
        seed_hash = int(hashlib.md5(mission_id.encode()).hexdigest()[:8], 16)
        self._mission_seed = (self._rng_seed ^ seed_hash) & 0xFFFFFFFF
    
    async def start(self):
        """분석기 시작"""
        if self.running:
            return
        
        self.running = True
        
        # 로거 초기화
        self.logger = await get_safety_logger(self.config)
        
        self.task = asyncio.create_task(self._run_loop())
    
    async def stop(self):
        """분석기 정지"""
        self.running = False
        
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
    
    async def _run_loop(self):
        """2Hz 메인 루프"""
        interval = 1.0 / self.analyzer_config.risk_analyzer_hz  # 0.5s
        while self.running:
            start = time.time()
            try:
                await self._analyze_cycle()
            except Exception as e:
                print(f"RiskAnalyzer cycle error: {e}")
            
            elapsed = time.time() - start
            await asyncio.sleep(max(0, interval - elapsed))
    
    async def _analyze_cycle(self):
        """단일 분석 사이클"""
        # 입력 데이터 수집 (캐시된 것 사용)
        input_data = self._cached_input
        if input_data is None:
            return
        
        # LLM 분석 시도
        analysis = await self._call_llm_with_timeout(input_data)
        
        # 폴백 사용 여부 확인
        if analysis.fallback_used:
            self._consecutive_timeouts += 1
            self.stats['fallback_used'] += 1
            
            # 연속 타임아웃 임계값 초과 시 폴백 모드 고정
            if self._consecutive_timeouts >= self.analyzer_config.fallback_threshold:
                print("Fallback mode activated: consecutive LLM timeouts exceeded threshold")
        else:
            self._consecutive_timeouts = 0
            self.stats['llm_success'] += 1
        
        # 최신 분석 결과 캐시
        self.latest_analysis = analysis
        self.stats['total_cycles'] += 1
        
        # 로그 기록
        if self.logger:
            input_dict = self._input_to_dict(input_data)
            await self.logger.log_risk_analysis(
                input_data=input_dict,
                analysis=analysis,
                latency_ms=analysis.analysis_time_ms,
                mission_id=analysis.mission_id,
                fallback_used=analysis.fallback_used
            )
    
    def update_input(self, vehicle_state: VehicleState = None,
                    deception_command: DeceptionCommand = None,
                    threat_assessment: ThreatAssessment = None,
                    apf_vo_status: Dict[str, Any] = None,
                    link_quality: LinkQuality = None,
                    llm_timeout_count: int = 0,
                    fallback_active: bool = False):
        """외부에서 입력 데이터 업데이트 (비동기 안전)"""
        self._cached_input = RiskAnalyzerInput(
            vehicle_state=vehicle_state or VehicleState(
                position=np.zeros(3), velocity=np.zeros(3), attitude=np.zeros(3),
                angular_velocity=np.zeros(3), timestamp=time.time()
            ),
            deception_command=deception_command,
            threat_assessment=threat_assessment,
            apf_vo_status=apf_vo_status or {'status': 'SAFE'},
            link_quality=link_quality or LinkQuality(),
            llm_timeout_count=llm_timeout_count,
            fallback_active=fallback_active
        )
    
    def _input_to_dict(self, input_data: RiskAnalyzerInput) -> Dict[str, Any]:
        """입력 데이터 → 딕셔너리 (로그 해시용)"""
        return {
            'vehicle_state': input_data.vehicle_state.__dict__ if hasattr(input_data.vehicle_state, '__dict__') else str(input_data.vehicle_state),
            'deception_command': input_data.deception_command.to_dict() if input_data.deception_command else None,
            'threat_assessment': input_data.threat_assessment.to_dict() if input_data.threat_assessment else None,
            'apf_vo_status': input_data.apf_vo_status,
            'link_quality': input_data.link_quality.to_dict() if hasattr(input_data.link_quality, 'to_dict') else str(input_data.link_quality),
            'llm_timeout_count': input_data.llm_timeout_count,
            'fallback_active': input_data.fallback_active,
        }
    
    async def _call_llm_with_timeout(self, input_data: RiskAnalyzerInput) -> RiskAnalysis:
        """LLM 호출 (타임아웃 + 폴백)"""
        start = time.time()
        self.stats['llm_calls'] += 1
        
        # 폴백 입력 구성
        fallback_input = FallbackRiskInput(
            position=input_data.vehicle_state.position,
            velocity=input_data.vehicle_state.velocity,
            battery_pct=getattr(input_data.vehicle_state, 'battery_pct', 80.0),
            apf_vo_status=input_data.apf_vo_status.get('status', 'SAFE'),
            link_per=input_data.link_quality.per_pct,
            link_rssi=input_data.link_quality.rssi_dbm,
            link_duration_s=getattr(input_data.link_quality, 'duration_s', 0),
            link_no_ack_count=getattr(input_data.link_quality, 'no_ack_count', 0),
            deception_active=input_data.deception_command is not None,
            validator_violations=[],
            fsm_state='DIVE_EXECUTE',
            pullup_alt_m=100.0,
            gps_healthy=True,
            llm_timeout_count=input_data.llm_timeout_count,
            fallback_active=input_data.fallback_active,
            mission_id=input_data.vehicle_state.mission_id if hasattr(input_data.vehicle_state, 'mission_id') else ''
        )
        
        # LLM 클라이언트 없으면 즉시 폴백
        if self._llm_client is None:
            return self._fallback_analysis(fallback_input, start)
        
        try:
            # 프롬프트 구성
            user_prompt = build_user_prompt(
                vehicle_state=self._vehicle_state_to_dict(input_data.vehicle_state),
                deception_command=input_data.deception_command.to_dict() if input_data.deception_command else None,
                threat_assessment=input_data.threat_assessment.to_dict() if input_data.threat_assessment else None,
                apf_vo_status=input_data.apf_vo_status,
                link_quality=input_data.link_quality.to_dict(),
                llm_status={'timeout_count': input_data.llm_timeout_count, 'fallback_active': input_data.fallback_active}
            )
            
            # Function Calling 호출
            response = await asyncio.wait_for(
                self._llm_client.chat.completions.create(
                    model=self.llm_config.model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": user_prompt}
                    ],
                    tools=TOOLS,
                    tool_choice=TOOL_CHOICE,
                    temperature=self.llm_config.temperature,
                    top_p=self.llm_config.top_p,
                    max_tokens=self.llm_config.max_tokens,
                    seed=self._mission_seed,
                ),
                timeout=self.config.llm_timeout_ms / 1000.0
            )
            
            # Function Calling 결과 파싱
            tool_calls = response.choices[0].message.tool_calls
            if not tool_calls:
                raise ValueError("No tool call in response")
            
            function_args = json.loads(tool_calls[0].function.arguments)
            analysis = self._parse_llm_response(function_args, start)
            analysis.fallback_used = False
            return analysis
            
        except asyncio.TimeoutError:
            self.stats['llm_timeouts'] += 1
            print(f"LLM timeout after {self.config.llm_timeout_ms}ms, using fallback")
            return self._fallback_analysis(fallback_input, start)
        except Exception as e:
            self.stats['llm_errors'] += 1
            print(f"LLM call error: {e}, using fallback")
            return self._fallback_analysis(fallback_input, start)
    
    def _fallback_analysis(self, fallback_input: FallbackRiskInput, 
                          start_time: float) -> RiskAnalysis:
        """폴백 모델로 분석"""
        analysis = self.fallback_model.analyze(fallback_input)
        analysis.analysis_time_ms = (time.time() - start_time) * 1000
        return analysis
    
    def _parse_llm_response(self, function_args: Dict[str, Any], 
                           start_time: float) -> RiskAnalysis:
        """LLM Function Calling 응답 → RiskAnalysis"""
        scenarios = []
        for s in function_args.get('scenarios', []):
            scenarios.append(RiskScenario(
                scenario_id=s['scenario_id'],
                name=RiskScenarioName(s['name']),
                probability=s['probability'],
                severity=s['severity'],
                mitigation=s['mitigation'],
                time_horizon_s=s['time_horizon_s'],
            ))
        
        return RiskAnalysis(
            scenarios=scenarios,
            overall_risk_score=function_args['overall_risk_score'],
            recommended_action=RecommendedAction(function_args['recommended_action']),
            confidence=function_args['confidence'],
            analysis_time_ms=(time.time() - start_time) * 1000,
            fallback_used=False,
            mission_id=getattr(self, 'mission_id', '')
        )
    
    def _vehicle_state_to_dict(self, state: VehicleState) -> Dict[str, Any]:
        return {
            'position': state.position.tolist(),
            'velocity': state.velocity.tolist(),
            'attitude': state.attitude.tolist(),
            'battery_pct': getattr(state, 'battery_pct', 80.0),
        }
    
    def get_latest_analysis(self) -> Optional[RiskAnalysis]:
        """최신 분석 결과 반환 (다른 컴포넌트에서 참조)"""
        return self.latest_analysis
    
    def get_stats(self) -> Dict[str, Any]:
        return self.stats.copy()


# 편의 함수
def create_risk_analyzer(config_path: str = "config/safety/safety_params.yaml") -> RiskAnalyzer:
    from .config import get_safety_config
    config = get_safety_config(config_path)
    return RiskAnalyzer(config)