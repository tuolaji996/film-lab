# Copyright (c) OpenMMLab. All rights reserved.
# Adapted from MMagic's BasicVSR and RealBasicVSR by Film Lab.
# PyTorch-only, single-batch CPU inference. See LICENSE and README.md.
import torch
from torch import nn
from torch.nn import functional as F

from .flow_warp import flow_warp


class ResidualBlock(nn.Module):
    def __init__(self):
        super().__init__()
        self.conv1 = nn.Conv2d(64, 64, 3, padding=1)
        self.conv2 = nn.Conv2d(64, 64, 3, padding=1)

    def forward(self, x):
        return self.conv2(F.relu_(self.conv1(x))).add_(x)


class ResidualStack(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.main = nn.Sequential(
            nn.Conv2d(channels, 64, 3, padding=1),
            nn.LeakyReLU(0.1, inplace=True),
            nn.Sequential(*(ResidualBlock() for _ in range(20)))
        )

    def forward(self, x):
        return self.main(x)


class FlowLayer(nn.Module):
    def __init__(self, c_in, c_out):
        super().__init__()
        self.conv = nn.Conv2d(c_in, c_out, 7, padding=3)
        self.activate = c_out != 2

    def forward(self, x):
        x = self.conv(x)
        return F.relu_(x) if self.activate else x


class FlowLevel(nn.Module):
    def __init__(self):
        super().__init__()
        channels = (8, 32, 64, 32, 16, 2)
        self.basic_module = nn.Sequential(*(FlowLayer(a, b)
            for a, b in zip(channels, channels[1:])))

    def forward(self, x):
        return self.basic_module(x)


class SPyNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.basic_module = nn.ModuleList(FlowLevel() for _ in range(6))
        for name in ('mean', 'std'):
            self.register_buffer(name, torch.empty(1, 3, 1, 1))

    def forward(self, ref, supp):
        h, w = ref.shape[-2:]
        H, W = (h + 31) // 32 * 32, (w + 31) // 32 * 32

        def pyramid(x):
            x = F.interpolate(x, size=(H, W), mode="bilinear", align_corners=False)
            stack = [(x - self.mean) / self.std]
            for _ in range(5):
                stack.append(F.avg_pool2d(stack[-1], 2))
            return reversed(stack)

        flow = ref.new_zeros(len(ref), 2, H // 32, W // 32)
        for i, (a, b) in enumerate(zip(pyramid(ref), pyramid(supp))):
            if i:
                flow = F.interpolate(flow, scale_factor=2, mode='bilinear', align_corners=True) * 2
            warped = flow_warp(b, flow.permute(0, 2, 3, 1), padding_mode="border")
            flow = flow + self.basic_module[i](torch.cat([a, warped, flow], dim=1))
        flow = F.interpolate(flow, size=(h, w), mode='bilinear', align_corners=False)
        flow[:, 0] *= w / W
        flow[:, 1] *= h / H
        return flow.permute(0, 2, 3, 1)


class Upsample(nn.Module):
    def __init__(self):
        super().__init__()
        self.upsample_conv = nn.Conv2d(64, 256, 3, padding=1)

    def forward(self, x):
        return F.pixel_shuffle(self.upsample_conv(x), 2)


class BasicVSR(nn.Module):
    def __init__(self):
        super().__init__()
        self.spynet = SPyNet()
        self.backward_resblocks = ResidualStack(67)
        self.forward_resblocks = ResidualStack(67)
        self.fusion = nn.Conv2d(128, 64, 1)
        self.upsample1 = Upsample()
        self.upsample2 = Upsample()
        self.conv_hr = nn.Conv2d(64, 64, 3, padding=1)
        self.conv_last = nn.Conv2d(64, 3, 3, padding=1)
        self.act = nn.LeakyReLU(0.1, inplace=True)

    def upscale(self, x):
        x = self.act(self.upsample1(x))
        x = self.act(self.upsample2(x))
        return self.conv_last(self.act(self.conv_hr(x)))

    def reconstruct(self, x, base):
        # Only the x4 reconstruction head is tiled. 3 pixels of LR halo
        # cover the four convolutions. Never tile motion or temporal features.
        out = F.interpolate(base, scale_factor=4, mode="bilinear", align_corners=False)
        h, w = x.shape[-2:]
        tile = max(16, 24576 // w)
        for top in range(0, h, tile):
            bottom = min(h, top + tile)
            start = max(0, top - 3)
            y = self.upscale(x[:, :, start:bottom + 3])
            out[:, :, top*4:bottom*4] += y[:, :, (top-start)*4:(bottom-start)*4]
        return out

    def forward(self, frames, first, last):
        n, _, h, w = frames.shape
        future = [None] * n
        hidden = frames.new_zeros(1, 64, h, w)
        for i in reversed(range(first, n)):
            x = frames[i:i+1]
            if i < n - 1:
                hidden = flow_warp(hidden, self.spynet(x, frames[i+1:i+2]))
            hidden = self.backward_resblocks(torch.cat([x, hidden], dim=1))
            future[i] = hidden

        hidden = torch.zeros_like(hidden)
        for i in range(last):
            x = frames[i:i+1]
            if i:
                hidden = flow_warp(hidden, self.spynet(x, frames[i-1:i]))
            hidden = self.forward_resblocks(torch.cat([x, hidden], dim=1))
            if i < first:
                continue
            fused = self.act(self.fusion(torch.cat([future[i], hidden], dim=1)))
            future[i] = None
            yield self.reconstruct(fused, x)


class RealBasicVSR(nn.Module):
    def __init__(self):
        super().__init__()
        self.image_cleaning = nn.Sequential(ResidualStack(3), nn.Conv2d(64, 3, 3, padding=1))
        self.basicvsr = BasicVSR()

    def forward(self, frames, first, last):
        for _ in range(3):
            residual = torch.cat([self.image_cleaning(x) for x in frames.split(1)])
            frames = frames + residual
            if residual.abs().mean() < 5 / 255:
                break
        return self.basicvsr(frames, first, last)
