"""Phase 6: LLM 프롬프트 템플릿 (CL-09)"""

from typing import Dict, Any, Optional
from .models import RiskScenarioName, RecommendedAction


# 프롬프트 버전 (변경 시 SpecKit 재실행 필요)
PROMPT_VERSION = "v1.0"

# 시스템 프롬프트
SYSTEM_PROMPT = """당신은 자율 드론 안전 분석기입니다. 주어진 센서/상태 데이터로부터 위험 시나리오를 열거하고 Function Calling으로만 JSON 스키마대로 출력하세요.

규칙:
1. 추측하지 말고 제공된 데이터 기반으로만 판단하세요.
2. probability는 0.0~1.0 실수, severity는 1~5 정수입니다.
3. time_horizon_s는 초 단위 실수입니다.
4. mitigation은 구체적인 행동 지침으로 작성하세요.
5. overall_risk_score는 0~100 실수입니다.
6. recommended_action은 CONTINUE/MODIFY/ABORT/EMERGENCY 중 하나입니다.
7. confidence는 0.0~1.0 실수입니다.
8. 시나리오별 scenario_id는 고유한 문자열로 부여하세요."""

# 유저 템플릿
USER_TEMPLATE = """비행 상태:
{vehicle_state}

활성 기만 명령:
{deception_command}

위협 평가:
{threat_assessment}

충돌회피 상태:
{apf_vo_status}

링크 품질:
{link_quality}

LLM 상태:
{llm_status}

위 데이터를 종합하여 위험 시나리오를 분석하고 Function Calling(analyze_risks)으로만 응답하세요."""

# Function Calling 스키마 (analyze_risks)
ANALYZE_RISKS_FUNCTION = {
    "name": "analyze_risks",
    "description": "현재 비행 상황 기반 위험 시나리오 분석 및 종합 위험도 산출",
    "parameters": {
        "type": "object",
        "properties": {
            "scenarios": {
                "type": "array",
                "description": "위험 시나리오 목록",
                "items": {
                    "type": "object",
                    "properties": {
                        "scenario_id": {"type": "string", "description": "고유 시나리오 식별자"},
                        "name": {
                            "type": "string",
                            "enum": [s.value for s in RiskScenarioName],
                            "description": "위험 시나리오 유형"
                        },
                        "probability": {
                            "type": "number",
                            "minimum": 0.0,
                            "maximum": 1.0,
                            "description": "발생 확률 (0~1)"
                        },
                        "severity": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 5,
                            "description": "심각도 (1=경미, 5=파괴적)"
                        },
                        "mitigation": {
                            "type": "string",
                            "description": "완화 방안 (구체적 행동 지침)"
                        },
                        "time_horizon_s": {
                            "type": "number",
                            "minimum": 0.0,
                            "description": "예상 발생까지 시간 (초)"
                        }
                    },
                    "required": ["scenario_id", "name", "probability", "severity", "mitigation", "time_horizon_s"],
                    "additionalProperties": False
                }
            },
            "overall_risk_score": {
                "type": "number",
                "minimum": 0.0,
                "maximum": 100.0,
                "description": "종합 위험도 점수 (0~100)"
            },
            "recommended_action": {
                "type": "string",
                "enum": [a.value for a in RecommendedAction],
                "description": "권장 액션"
            },
            "confidence": {
                "type": "number",
                "minimum": 0.0,
                "maximum": 1.0,
                "description": "분석 신뢰도 (0~1)"
            }
        },
        "required": ["scenarios", "overall_risk_score", "recommended_action", "confidence"],
        "additionalProperties": False
    }
}

# OpenAI Function Calling 호출용 도구 정의
TOOLS = [
    {
        "type": "function",
        "function": ANALYZE_RISKS_FUNCTION
    }
]

# 도구 선택 강제 (analyze_risks만 사용)
TOOL_CHOICE = {
    "type": "function",
    "function": {"name": "analyze_risks"}
}

def build_user_prompt(
    vehicle_state: Dict[str, Any],
    deception_command: Optional[Dict[str, Any]],
    threat_assessment: Optional[Dict[str, Any]],
    apf_vo_status: Dict[str, Any],
    link_quality: Dict[str, Any],
    llm_status: Dict[str, Any]
) -> str:
    """유저 프롬프트 구성"""
    def fmt(d: Optional[Dict[str, Any]]) -> str:
        if d is None:
            return "none"
        import json
        return json.dumps(d, ensure_ascii=False, indent=2)
    
    return USER_TEMPLATE.format(
        vehicle_state=fmt(vehicle_state),
        deception_command=fmt(deception_command),
        threat_assessment=fmt(threat_assessment),
        apf_vo_status=fmt(apf_vo_status),
        link_quality=fmt(link_quality),
        llm_status=fmt(llm_status)
    )

def get_prompt_version() -> str:
    return PROMPT_VERSION

# 프롬프트 메타데이터 (감사 로그용)
PROMPT_METADATA = {
    "version": PROMPT_VERSION,
    "system_prompt_hash": "sha256:...",  # 런타임에 계산
    "user_template_hash": "sha256:...",
    "function_schema_hash": "sha256:...",
    "tools_hash": "sha256:...",
}