#!/usr/bin/env python3
"""
VIO Training Pipeline for Q250-V3-Opti

Trains the VIO network on simulated/real data.
Designed to run on target PC (WSL2/RTX 5070) with GPU.
"""

import os
import argparse
import json
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from torch.cuda.amp import GradScaler, autocast

from nongps.vio_network import VIONetwork, VIOConfig, vio_loss, save_vio_model, load_vio_model


class VIODataset(Dataset):
    """Dataset for VIO training from collected sequences."""

    def __init__(
        self,
        dataset_path: str,
        split: str = "train",
        sequence_length: int = 5,
        image_size: Tuple[int, int] = (256, 512),
        augment: bool = True,
    ):
        self.dataset_path = Path(dataset_path)
        self.sequence_length = sequence_length
        self.image_size = image_size
        self.augment = augment

        # Load dataset index
        with open(self.dataset_path / "dataset_index.json", 'r') as f:
            index = json.load(f)

        # Load split
        splits_dir = self.dataset_path / "splits"
        if (splits_dir / f"{split}.txt").exists():
            with open(splits_dir / f"{split}.txt", 'r') as f:
                self.sequence_ids = [line.strip() for line in f]
        else:
            # Create split if not exists
            self.sequence_ids = self._create_split(index['sequences'], split)

        print(f"Loaded {len(self.sequence_ids)} sequences for {split}")

    def _create_split(self, sequences: List[Dict], split: str) -> List[str]:
        """Create train/val/test split."""
        np.random.seed(42)
        sequence_ids = [s['sequence_id'] for s in sequences]
        np.random.shuffle(sequence_ids)

        n = len(sequence_ids)
        n_train = int(n * 0.7)
        n_val = int(n * 0.15)

        if split == "train":
            return sequence_ids[:n_train]
        elif split == "val":
            return sequence_ids[n_train:n_train + n_val]
        else:
            return sequence_ids[n_train + n_val:]

    def __len__(self) -> int:
        return len(self.sequence_ids)

    def __getitem__(self, idx: int) -> Dict[str, torch.Tensor]:
        seq_id = self.sequence_ids[idx]

        # Load metadata
        with open(self.dataset_path / "metadata" / f"{seq_id}.json", 'r') as f:
            meta = json.load(f)

        # Load images
        images = []
        for img_file in meta['image_files']:
            img = np.load(self.dataset_path / img_file)  # Assuming .npy for speed
            # Or use cv2.imread for .png
            img = img.astype(np.float32) / 255.0
            img = np.transpose(img, (2, 0, 1))  # HWC -> CHW
            images.append(img)

        # Load IMU
        imu_data = np.load(self.dataset_path / meta['imu_file'])
        imu = np.stack([imu_data['accel'], imu_data['gyro']], axis=-1)  # (T, 6)

        # Load poses
        pose_data = np.load(self.dataset_path / meta['gt_poses_file'])
        positions = pose_data['positions']  # (T, 3)
        quaternions = pose_data['quaternions']  # (T, 4)

        # Create relative poses (ground truth)
        gt_poses = np.concatenate([
            positions[1:] - positions[:-1],  # translation
            self._quat_to_axis_angle(quaternions[1:], quaternions[:-1])  # rotation
        ], axis=1)

        # Sample sequence
        T = len(images)
        if T < self.sequence_length:
            # Pad if needed
            pad_len = self.sequence_length - T
            images = images + [images[-1]] * pad_len
            imu = np.pad(imu, ((0, pad_len), (0, 0)), mode='edge')
            gt_poses = np.pad(gt_poses, ((0, pad_len), (0, 0)), mode='edge')
            T = self.sequence_length

        start_idx = np.random.randint(0, T - self.sequence_length + 1)

        # Stack sequences
        img_seq = np.stack(images[start_idx:start_idx + self.sequence_length])  # (seq_len, C, H, W)
        imu_seq = imu[start_idx:start_idx + self.sequence_length]  # (seq_len, 6)
        gt_seq = gt_poses[start_idx:start_idx + self.sequence_length - 1]  # (seq_len-1, 6)

        return {
            'images': torch.from_numpy(img_seq).float(),
            'imu': torch.from_numpy(imu_seq).float(),
            'gt_poses': torch.from_numpy(gt_seq).float(),
        }

    def _quat_to_axis_angle(self, q1: np.ndarray, q2: np.ndarray) -> np.ndarray:
        """Convert relative quaternion to axis-angle."""
        # q_rel = q1 * q2^-1
        w1, x1, y1, z1 = q1[:, 0], q1[:, 1], q1[:, 2], q1[:, 3]
        w2, x2, y2, z2 = q2[:, 0], q2[:, 1], q2[:, 2], q2[:, 3]

        # Inverse of q2
        q2_inv = np.stack([w2, -x2, -y2, -z2], axis=1)

        # Multiply q1 * q2_inv
        w = w1 * q2_inv[:, 0] - x1 * q2_inv[:, 1] - y1 * q2_inv[:, 2] - z1 * q2_inv[:, 3]
        x = w1 * q2_inv[:, 1] + x1 * q2_inv[:, 0] + y1 * q2_inv[:, 3] - z1 * q2_inv[:, 2]
        y = w1 * q2_inv[:, 2] - x1 * q2_inv[:, 3] + y1 * q2_inv[:, 0] + z1 * q2_inv[:, 1]
        z = w1 * q2_inv[:, 3] + x1 * q2_inv[:, 2] - y1 * q2_inv[:, 1] + z1 * q2_inv[:, 0]

        # Convert to axis-angle
        angle = 2 * np.arccos(np.clip(w, -1, 1))
        sin_half = np.sqrt(x*x + y*y + z*z)
        mask = sin_half > 1e-6
        axis_angle = np.zeros((len(w), 3))
        axis_angle[mask] = np.stack([x[mask], y[mask], z[mask]], axis=1) * (angle[mask] / sin_half[mask])[:, None]

        return axis_angle


def train_vio(
    dataset_path: str,
    output_dir: str,
    epochs: int = 100,
    batch_size: int = 8,
    lr: float = 1e-4,
    sequence_length: int = 5,
    image_size: Tuple[int, int] = (256, 512),
    device: str = "cuda",
    resume: Optional[str] = None,
):
    """Main training loop."""

    # Setup
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    # Datasets
    train_dataset = VIODataset(dataset_path, "train", sequence_length, image_size)
    val_dataset = VIODataset(dataset_path, "val", sequence_length, image_size, augment=False)

    train_loader = DataLoader(
        train_dataset, batch_size=batch_size, shuffle=True,
        num_workers=4, pin_memory=True, drop_last=True
    )
    val_loader = DataLoader(
        val_dataset, batch_size=batch_size, shuffle=False,
        num_workers=2, pin_memory=True
    )

    # Model
    config = VIOConfig(
        image_height=image_size[0],
        image_width=image_size[1],
        sequence_length=sequence_length,
    )
    model = VIONetwork(config).to(device)

    # Optimizer
    optimizer = optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-5)
    scheduler = optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=epochs)

    # Mixed precision
    scaler = GradScaler()

    # Resume
    start_epoch = 0
    best_val_loss = float('inf')
    if resume:
        checkpoint = torch.load(resume, map_location=device)
        model.load_state_dict(checkpoint['model_state_dict'])
        optimizer.load_state_dict(checkpoint['optimizer_state_dict'])
        start_epoch = checkpoint['epoch'] + 1
        best_val_loss = checkpoint['loss']
        print(f"Resumed from epoch {start_epoch}, best val loss: {best_val_loss:.4f}")

    # Training loop
    for epoch in range(start_epoch, epochs):
        # Train
        model.train()
        train_losses = []

        for batch_idx, batch in enumerate(train_loader):
            images = batch['images'].to(device, non_blocking=True)
            imu = batch['imu'].to(device, non_blocking=True)
            gt_poses = batch['gt_poses'].to(device, non_blocking=True)

            optimizer.zero_grad()

            with autocast():
                pred_poses = model(images, imu)
                loss, loss_dict = vio_loss(pred_poses, gt_poses, beta=0.1)

            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()

            train_losses.append(loss_dict)

            if batch_idx % 10 == 0:
                print(f"Epoch {epoch} [{batch_idx}/{len(train_loader)}] "
                      f"Loss: {loss_dict['total']:.4f} "
                      f"(trans: {loss_dict['translation']:.4f}, rot: {loss_dict['rotation']:.4f})")

        # Validation
        model.eval()
        val_losses = []

        with torch.no_grad():
            for batch in val_loader:
                images = batch['images'].to(device, non_blocking=True)
                imu = batch['imu'].to(device, non_blocking=True)
                gt_poses = batch['gt_poses'].to(device, non_blocking=True)

                with autocast():
                    pred_poses = model(images, imu)
                    loss, loss_dict = vio_loss(pred_poses, gt_poses, beta=0.1)

                val_losses.append(loss_dict)

        # Average losses
        avg_train = {k: np.mean([d[k] for d in train_losses]) for k in train_losses[0]}
        avg_val = {k: np.mean([d[k] for d in val_losses]) for k in val_losses[0]}

        print(f"\nEpoch {epoch} Summary:")
        print(f"  Train - Total: {avg_train['total']:.4f}, "
              f"Trans: {avg_train['translation']:.4f}, Rot: {avg_train['rotation']:.4f}")
        print(f"  Val   - Total: {avg_val['total']:.4f}, "
              f"Trans: {avg_val['translation']:.4f}, Rot: {avg_val['rotation']:.4f}")

        # Save checkpoint
        if avg_val['total'] < best_val_loss:
            best_val_loss = avg_val['total']
            save_vio_model(
                model, optimizer, epoch, best_val_loss,
                str(output_path / "vio_best.pth")
            )
            print(f"  Saved best model (val loss: {best_val_loss:.4f})")

        # Save latest
        save_vio_model(
            model, optimizer, epoch, avg_val['total'],
            str(output_path / "vio_latest.pth")
        )

        scheduler.step()

    print(f"\nTraining complete. Best val loss: {best_val_loss:.4f}")
    return model


def export_onnx(model: VIONetwork, output_path: str, device: str = "cuda"):
    """Export model to ONNX for deployment."""
    model.eval()
    dummy_images = torch.randn(1, 5, 3, 256, 512).to(device)
    dummy_imu = torch.randn(1, 5, 6).to(device)

    torch.onnx.export(
        model,
        (dummy_images, dummy_imu),
        output_path,
        input_names=['images', 'imu'],
        output_names=['poses'],
        dynamic_axes={
            'images': {0: 'batch'},
            'imu': {0: 'batch'},
            'poses': {0: 'batch'},
        },
        opset_version=14,
    )
    print(f"Exported ONNX model to {output_path}")


def main():
    parser = argparse.ArgumentParser(description="VIO Training Pipeline")
    parser.add_argument("--dataset", type=str, required=True, help="Path to dataset")
    parser.add_argument("--output", type=str, default="./checkpoints", help="Output directory")
    parser.add_argument("--epochs", type=int, default=100, help="Number of epochs")
    parser.add_argument("--batch-size", type=int, default=8, help="Batch size")
    parser.add_argument("--lr", type=float, default=1e-4, help="Learning rate")
    parser.add_argument("--seq-len", type=int, default=5, help="Sequence length")
    parser.add_argument("--device", type=str, default="cuda", help="Device (cuda/cpu)")
    parser.add_argument("--resume", type=str, help="Resume from checkpoint")
    parser.add_argument("--export-onnx", type=str, help="Export ONNX after training")
    args = parser.parse_args()

    # Check CUDA
    if args.device == "cuda" and not torch.cuda.is_available():
        print("CUDA not available, falling back to CPU")
        args.device = "cpu"

    print(f"Training on {args.device}")
    if args.device == "cuda":
        print(f"GPU: {torch.cuda.get_device_name()}")
        print(f"Memory: {torch.cuda.get_device_properties(0).total_memory / 1e9:.1f} GB")

    model = train_vio(
        dataset_path=args.dataset,
        output_dir=args.output,
        epochs=args.epochs,
        batch_size=args.batch_size,
        lr=args.lr,
        sequence_length=args.seq_len,
        device=args.device,
        resume=args.resume,
    )

    if args.export_onnx:
        export_onnx(model, args.export_onnx, args.device)


if __name__ == "__main__":
    main()