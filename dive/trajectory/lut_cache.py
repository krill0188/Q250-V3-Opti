"""LUT 캐시 (LRU + JSON 영속화)"""

import json
import time
from pathlib import Path
from collections import OrderedDict
from typing import Optional, Tuple
from threading import Lock

import numpy as np

from .config import get_dive_config, DiveConfig
from .models import DiveTrajectory, TrajectoryPoint


class LUTCache:
    """
    다이브 궤적 LUT (Look-Up Table) 캐시
    
    키: (진입고도, 다이브각도, 진입속도, 목표풀업고도) 양자화
    값: DiveTrajectory
    
    LRU 정책 + JSON 파일 영속화
    """
    
    def __init__(self, config: Optional[DiveConfig] = None):
        self.config = config or get_dive_config()
        self.max_entries = self.config.lut.max_entries
        self.quantization = self.config.lut.quantization
        self.persistence_path = Path(self.config.lut.persistence_path)
        
        self._cache: OrderedDict[Tuple, DiveTrajectory] = OrderedDict()
        self._lock = Lock()
        self._hits = 0
        self._misses = 0
        
        self._load_from_disk()
    
    def _quantize_key(self, alt: float, angle: float, 
                      speed: float, pullup: float) -> Tuple:
        """파라미터를 양자화된 튜플 키로 변환"""
        q = self.quantization
        return (
            round(alt / q.alt_m) * q.alt_m,
            round(angle / q.angle_deg) * q.angle_deg,
            round(speed / q.speed_mps) * q.speed_mps,
            round(pullup / q.pullup_m) * q.pullup_m
        )
    
    def get(self, alt: float, angle: float, 
            speed: float, pullup: float) -> Optional[DiveTrajectory]:
        """캐시 조회 (LRU 업데이트)"""
        key = self._quantize_key(alt, angle, speed, pullup)
        
        with self._lock:
            if key in self._cache:
                # LRU: 최근 사용으로 이동
                traj = self._cache.pop(key)
                self._cache[key] = traj
                self._hits += 1
                return traj
            
            self._misses += 1
            return None
    
    def put(self, alt: float, angle: float, 
            speed: float, pullup: float, traj: DiveTrajectory):
        """캐시 저장 (LRU 제거 정책)"""
        key = self._quantize_key(alt, angle, speed, pullup)
        
        with self._lock:
            if key in self._cache:
                self._cache.pop(key)
            elif len(self._cache) >= self.max_entries:
                # LRU 제거 (가장 오래된 항목)
                self._cache.popitem(last=False)
            
            self._cache[key] = traj
        
        # 비동기 저장 (별도 스레드 권장, 여기선 동기)
        self._save_to_disk()
    
    def _save_to_disk(self):
        """캐시를 JSON 파일로 저장"""
        try:
            self.persistence_path.parent.mkdir(parents=True, exist_ok=True)
            
            # 직렬화 가능한 형태로 변환
            serializable = {}
            for key, traj in self._cache.items():
                serializable[str(key)] = {
                    'points': [
                        {
                            'position': p.position.tolist(),
                            'velocity': p.velocity.tolist(),
                            'acceleration': p.acceleration.tolist(),
                            'yaw': p.yaw,
                            'timestamp': p.timestamp
                        }
                        for p in traj.points
                    ],
                    'method': traj.method,
                    'constraints_satisfied': traj.constraints_satisfied,
                    'pullup_index': traj.pullup_index,
                    'generation_time_ms': traj.generation_time_ms
                }
            
            data = {
                'version': 1,
                'entries': serializable,
                'stats': {'hits': self._hits, 'misses': self._misses}
            }
            
            with open(self.persistence_path, 'w') as f:
                json.dump(data, f, indent=2)
                
        except Exception as e:
            print(f"LUT cache save failed: {e}")
    
    def _load_from_disk(self):
        """디스크에서 캐시 로드"""
        if not self.persistence_path.exists():
            return
        
        try:
            with open(self.persistence_path, 'r') as f:
                data = json.load(f)
            
            for key_str, traj_data in data.get('entries', {}).items():
                # 키 파싱
                key = eval(key_str)  # 안전한 환경에서만 사용
                
                points = []
                for p in traj_data['points']:
                    points.append(TrajectoryPoint(
                        position=np.array(p['position'], dtype=np.float64),
                        velocity=np.array(p['velocity'], dtype=np.float64),
                        acceleration=np.array(p['acceleration'], dtype=np.float64),
                        yaw=p['yaw'],
                        timestamp=p['timestamp']
                    ))
                
                traj = DiveTrajectory(
                    points=points,
                    method=traj_data['method'],
                    constraints_satisfied=traj_data['constraints_satisfied'],
                    pullup_index=traj_data['pullup_index'],
                    generation_time_ms=traj_data['generation_time_ms']
                )
                
                self._cache[key] = traj
            
            self._hits = data.get('stats', {}).get('hits', 0)
            self._misses = data.get('stats', {}).get('misses', 0)
            
            print(f"LUT cache loaded: {len(self._cache)} entries, "
                  f"hits={self._hits}, misses={self._misses}")
                  
        except Exception as e:
            print(f"LUT cache load failed: {e}")
    
    def get_stats(self) -> dict:
        """캐시 통계"""
        total = self._hits + self._misses
        hit_rate = self._hits / total if total > 0 else 0.0
        return {
            'entries': len(self._cache),
            'max_entries': self.max_entries,
            'hits': self._hits,
            'misses': self._misses,
            'hit_rate': hit_rate
        }
    
    def clear(self):
        """캐시 비우기"""
        with self._lock:
            self._cache.clear()
            self._hits = 0
            self._misses = 0
        self._save_to_disk()