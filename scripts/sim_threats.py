"""Phase 5: 시뮬레이션 위협 주입기 (CL-01, 테스트용)"""

import asyncio
import time
import argparse
import sys
from typing import List, Optional
import numpy as np
from numpy.typing import NDArray

# deception 패키지 경로 추가
sys.path.insert(0, '/Users/amaster/projectm/Q250-V3-Opti')

from deception.config import get_deception_config, DeceptionConfig
from deception.models import ThreatType, ThreatTrack
from deception.threat_assessment import ThreatAssessmentEngine, inject_sim_threat


class SimThreatInjector:
    """
    시뮬레이션 위협 주입기
    
    기능:
    - 다양한 위협 시나리오 정의 (레이더/IR/광학/RF/복합)
    - MAVLink 커스텀 메시지로 위협 주입
    - CLI 인터페이스 제공
    - 결정론적 시나리오 재현 (시드 고정)
    """
    
    SCENARIOS = {
        'radar': {
            'description': '레이더 유도 미사일 (원거리, 고속 접근)',
            'threat_type': ThreatType.RADAR,
            'range_m': 5000.0,
            'speed_mps': 300.0,
            'rcs': 10.0,
            'duration_s': 30.0,
        },
        'ir': {
            'description': 'IR 시커 미사일 (중거리, 열원 추적)',
            'threat_type': ThreatType.IR,
            'range_m': 2000.0,
            'speed_mps': 250.0,
            'rcs': 0.0,
            'duration_s': 20.0,
        },
        'optical': {
            'description': '광학/비주얼 추적 (근거리, 저속)',
            'threat_type': ThreatType.OPTICAL,
            'range_m': 1000.0,
            'speed_mps': 50.0,
            'rcs': 0.0,
            'duration_s': 30.0,
        },
        'rf': {
            'description': 'RF 재머/데이터링크 위협',
            'threat_type': ThreatType.RF,
            'range_m': 3000.0,
            'speed_mps': 0.0,  # 고정 위치
            'rcs': 0.0,
            'duration_s': 60.0,
        },
        'multi': {
            'description': '복합 위협 (레이더 + IR 동시)',
            'threat_type': 'MULTI',
            'threats': [
                {'type': ThreatType.RADAR, 'range': 4000.0, 'speed': 280.0, 'bearing': 45.0},
                {'type': ThreatType.IR, 'range': 1500.0, 'speed': 220.0, 'bearing': 135.0},
            ],
            'duration_s': 30.0,
        },
    }
    
    def __init__(self, config: DeceptionConfig = None):
        self.config = config or get_deception_config()
        self.threat_engine: Optional[ThreatAssessmentEngine] = None
        self.running = False
        self.active_tasks: List[asyncio.Task] = []
    
    def set_threat_engine(self, engine: ThreatAssessmentEngine):
        """위협 평가 엔진 설정"""
        self.threat_engine = engine
    
    async def run_scenario(self, scenario_name: str, mission_id: str = "", 
                          seed: int = 42) -> bool:
        """시나리오 실행"""
        if scenario_name not in self.SCENARIOS:
            print(f"Unknown scenario: {scenario_name}")
            print(f"Available: {list(self.SCENARIOS.keys())}")
            return False
        
        if not self.threat_engine:
            print("Threat engine not set")
            return False
        
        scenario = self.SCENARIOS[scenario_name]
        print(f"Starting scenario: {scenario_name} - {scenario['description']}")
        
        self.running = True
        self.threat_engine.set_mission_id(mission_id or f"sim_{scenario_name}_{int(time.time())}")
        
        if scenario.get('threat_type') == 'MULTI':
            await self._run_multi_scenario(scenario)
        else:
            await self._run_single_scenario(scenario)
        
        self.running = False
        return True
    
    async def _run_single_scenario(self, scenario: dict):
        """단일 위협 시나리오"""
        threat_type = scenario['threat_type']
        range_m = scenario['range_m']
        speed_mps = scenario['speed_mps']
        duration_s = scenario['duration_s']
        rcs = scenario.get('rcs', 0.0)
        
        # 방위각 랜덤 (결정론적)
        rng = np.random.default_rng(seed or 42)
        bearing = rng.uniform(0, 360)
        elevation = rng.uniform(-10, 10)
        
        await inject_sim_threat(
            self.threat_engine,
            threat_type=threat_type,
            range_m=range_m,
            bearing_deg=bearing,
            speed_mps=speed_mps,
            duration_s=duration_s
        )
    
    async def _run_multi_scenario(self, scenario: dict):
        """다중 위협 시나리오"""
        threats = scenario['threats']
        duration_s = scenario['duration_s']
        
        tasks = []
        for i, t in enumerate(threats):
            task = asyncio.create_task(inject_sim_threat(
                self.threat_engine,
                threat_type=t['type'],
                range_m=t['range'],
                bearing_deg=t['bearing'],
                speed_mps=t['speed'],
                duration_s=duration_s
            ))
            tasks.append(task)
        
        # 모든 위협 병렬 실행
        await asyncio.gather(*tasks)
    
    async def inject_custom_threat(self, threat_type: ThreatType,
                                  range_m: float, bearing_deg: float,
                                  speed_mps: float, duration_s: float,
                                  rcs: float = 0.0,
                                  elevation_deg: float = 0.0,
                                  confidence: float = 0.9):
        """커스텀 위협 직접 주입"""
        if not self.threat_engine:
            return False
        
        await inject_sim_threat(
            self.threat_engine,
            threat_type=threat_type,
            range_m=range_m,
            bearing_deg=bearing_deg,
            speed_mps=speed_mps,
            duration_s=duration_s
        )
        return True
    
    def list_scenarios(self):
        """사용 가능한 시나리오 목록"""
        print("Available scenarios:")
        for name, info in self.SCENARIOS.items():
            print(f"  {name}: {info['description']}")


# CLI 엔트리포인트
async def main():
    parser = argparse.ArgumentParser(description='Phase 5 시뮬레이션 위협 주입기')
    parser.add_argument('--scenario', type=str, required=True,
                       choices=list(SimThreatInjector.SCENARIOS.keys()) + ['list'],
                       help='시나리오 이름 (list로 목록 확인)')
    parser.add_argument('--mission-id', type=str, default='',
                       help='미션 ID (로그 연동용)')
    parser.add_argument('--seed', type=int, default=None,
                       help='랜덤 시드 (결정론적 재현용)')
    parser.add_argument('--config', type=str, default='config/deception/deception_params.yaml',
                       help='설정 파일 경로')
    parser.add_argument('--duration', type=float, default=None,
                       help='시나리오 지속시간 오버라이드 (초)')
    
    args = parser.parse_args()
    
    if args.scenario == 'list':
        injector = SimThreatInjector()
        injector.list_scenarios()
        return 0
    
    # 설정 로드
    config = DeceptionConfig.from_yaml(args.config)
    
    # 위협 평가 엔진 생성 (시뮬용)
    threat_engine = ThreatAssessmentEngine(config)
    await threat_engine.start()
    
    # 주입기 생성
    injector = SimThreatInjector(config)
    injector.set_threat_engine(threat_engine)
    
    # 시나리오 실행
    try:
        success = await injector.run_scenario(args.scenario, args.mission_id, args.seed)
        await threat_engine.stop()
        return 0 if success else 1
    except KeyboardInterrupt:
        print("\nInterrupted")
        await threat_engine.stop()
        return 1
    except Exception as e:
        print(f"Error: {e}")
        await threat_engine.stop()
        return 1


if __name__ == '__main__':
    sys.exit(asyncio.run(main()))