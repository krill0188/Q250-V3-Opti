"""다이브 상태 머신 (FSM)"""

from enum import Enum, auto
from dataclasses import dataclass
from typing import Optional, Dict, Callable, List
import time


class DiveState(Enum):
    """다이브 상태"""
    IDLE = auto()
    DIVE_ENTRY = auto()
    DIVE_EXECUTE = auto()
    PULLUP = auto()
    RECOVERY = auto()
    EMERGENCY = auto()


@dataclass
class StateTransition:
    """상태 전이 정의"""
    from_state: DiveState
    to_state: DiveState
    condition: Callable[[], bool]  # 전이 조건 함수
    action: Optional[Callable[[], None]] = None  # 전이 시 실행할 액션
    priority: int = 0  # 동시 조건 시 우선순위


class DiveFSM:
    """
    다이브 어택 유한 상태 머신
    
    상태 전이도:
    IDLE → DIVE_ENTRY → DIVE_EXECUTE → PULLUP → RECOVERY → CRUISE (IDLE로 복귀)
                    ↓
                EMERGENCY (임시) → PULLUP/IDLE
    """
    
    def __init__(self):
        self.current_state = DiveState.IDLE
        self.previous_state = DiveState.IDLE
        self.state_start_time: float = 0.0
        self.transition_history: List[Dict] = []
        
        # 전이 조건들 (우선순위 내림차순)
        self.transitions: List[StateTransition] = [
            # EMERGENCY는 어디서든 진입 가능 (최우선)
            StateTransition(
                from_state=DiveState.DIVE_ENTRY,
                to_state=DiveState.EMERGENCY,
                condition=lambda: self._emergency_requested,
                priority=100
            ),
            StateTransition(
                from_state=DiveState.DIVE_EXECUTE,
                to_state=DiveState.EMERGENCY,
                condition=lambda: self._emergency_requested,
                priority=100
            ),
            StateTransition(
                from_state=DiveState.PULLUP,
                to_state=DiveState.EMERGENCY,
                condition=lambda: self._emergency_requested,
                priority=100
            ),
            
            # IDLE → DIVE_ENTRY
            StateTransition(
                from_state=DiveState.IDLE,
                to_state=DiveState.DIVE_ENTRY,
                condition=lambda: self._dive_command_received,
                priority=50
            ),
            
            # DIVE_ENTRY → DIVE_EXECUTE
            StateTransition(
                from_state=DiveState.DIVE_ENTRY,
                to_state=DiveState.DIVE_EXECUTE,
                condition=lambda: self._entry_complete,
                action=lambda: self._on_execute_start(),
                priority=50
            ),
            
            # DIVE_EXECUTE → PULLUP (풀업 트리거)
            StateTransition(
                from_state=DiveState.DIVE_EXECUTE,
                to_state=DiveState.PULLUP,
                condition=lambda: self._pullup_triggered,
                action=lambda: self._on_pullup_start(),
                priority=80
            ),
            
            # DIVE_EXECUTE → PULLUP (궤적 완료)
            StateTransition(
                from_state=DiveState.DIVE_EXECUTE,
                to_state=DiveState.PULLUP,
                condition=lambda: self._trajectory_complete,
                action=lambda: self._on_pullup_start(),
                priority=70
            ),
            
            # PULLUP → RECOVERY
            StateTransition(
                from_state=DiveState.PULLUP,
                to_state=DiveState.RECOVERY,
                condition=lambda: self._pullup_complete,
                action=lambda: self._on_recovery_start(),
                priority=60
            ),
            
            # RECOVERY → IDLE (CRUISE 복귀)
            StateTransition(
                from_state=DiveState.RECOVERY,
                to_state=DiveState.IDLE,
                condition=lambda: self._recovery_complete,
                action=lambda: self._on_idle_return(),
                priority=50
            ),
            
            # EMERGENCY → PULLUP (비상 풀업)
            StateTransition(
                from_state=DiveState.EMERGENCY,
                to_state=DiveState.PULLUP,
                condition=lambda: self._emergency_pullup_ready,
                action=lambda: self._on_emergency_pullup(),
                priority=90
            ),
            
            # EMERGENCY → IDLE (비상 종료)
            StateTransition(
                from_state=DiveState.EMERGENCY,
                to_state=DiveState.IDLE,
                condition=lambda: self._emergency_cleared,
                action=lambda: self._on_emergency_cleared(),
                priority=80
            ),
        ]
        
        # 플래그들 (외부에서 설정)
        self._dive_command_received = False
        self._entry_complete = False
        self._pullup_triggered = False
        self._trajectory_complete = False
        self._pullup_complete = False
        self._recovery_complete = False
        self._emergency_requested = False
        self._emergency_pullup_ready = False
        self._emergency_cleared = False
        
        # 콜백
        self.on_state_change: Optional[Callable[[DiveState, DiveState], None]] = None
    
    def update(self) -> bool:
        """
        FSM 업데이트 (매 루프 호출)
        
        Returns:
            상태 변경 여부
        """
        # 현재 상태에서 가능한 전이 찾기
        available = [t for t in self.transitions 
                    if t.from_state == self.current_state]
        
        # 우선순위 내림차순 정렬
        available.sort(key=lambda t: -t.priority)
        
        for transition in available:
            if transition.condition():
                return self._transition(transition)
        
        return False
    
    def _transition(self, transition: StateTransition) -> bool:
        """상태 전이 실행"""
        old_state = self.current_state
        new_state = transition.to_state
        
        # 히스토리 기록
        self.transition_history.append({
            'from': old_state.name,
            'to': new_state.name,
            'time': time.time(),
            'duration': time.time() - self.state_start_time
        })
        
        # 상태 변경
        self.previous_state = old_state
        self.current_state = new_state
        self.state_start_time = time.time()
        
        # 액션 실행
        if transition.action:
            try:
                transition.action()
            except Exception as e:
                print(f"FSM action failed: {e}")
        
        # 콜백 호출
        if self.on_state_change:
            try:
                self.on_state_change(old_state, new_state)
            except Exception as e:
                print(f"FSM callback failed: {e}")
        
        return True
    
    def force_transition(self, target_state: DiveState) -> bool:
        """강제 상태 전이 (비상용)"""
        transition = StateTransition(
            from_state=self.current_state,
            to_state=target_state,
            condition=lambda: True,
            priority=200
        )
        return self._transition(transition)
    
    def get_state(self) -> DiveState:
        return self.current_state
    
    def get_state_name(self) -> str:
        return self.current_state.name
    
    def get_time_in_state(self) -> float:
        return time.time() - self.state_start_time
    
    def get_history(self) -> List[Dict]:
        return self.transition_history.copy()
    
    # === 외부 제어 플래그 설정 메서드 ===
    
    def set_dive_command(self, received: bool):
        """다이브 명령 수신"""
        self._dive_command_received = received
    
    def set_entry_complete(self, complete: bool):
        """진입 완료"""
        self._entry_complete = complete
    
    def set_pullup_triggered(self, triggered: bool):
        """풀업 트리거"""
        self._pullup_triggered = triggered
    
    def set_trajectory_complete(self, complete: bool):
        """궤적 완료"""
        self._trajectory_complete = complete
    
    def set_pullup_complete(self, complete: bool):
        """풀업 완료"""
        self._pullup_complete = complete
    
    def set_recovery_complete(self, complete: bool):
        """회복 완료"""
        self._recovery_complete = complete
    
    def set_emergency(self, emergency: bool):
        """비상 요청"""
        self._emergency_requested = emergency
    
    def set_emergency_pullup_ready(self, ready: bool):
        self._emergency_pullup_ready = ready
    
    def set_emergency_cleared(self, cleared: bool):
        self._emergency_cleared = cleared
    
    # === 내부 콜백 ===
    
    def _on_execute_start(self):
        """실행 단계 시작"""
        pass
    
    def _on_pullup_start(self):
        """풀업 시작"""
        pass
    
    def _on_recovery_start(self):
        """회복 시작"""
        pass
    
    def _on_idle_return(self):
        """IDLE 복귀"""
        # 플래그 리셋
        self._dive_command_received = False
        self._entry_complete = False
        self._pullup_triggered = False
        self._trajectory_complete = False
        self._pullup_complete = False
        self._recovery_complete = False
        self._emergency_requested = False
        self._emergency_pullup_ready = False
        self._emergency_cleared = False
    
    def _on_emergency_pullup(self):
        """비상 풀업"""
        pass
    
    def _on_emergency_cleared(self):
        """비상 해제"""
        pass