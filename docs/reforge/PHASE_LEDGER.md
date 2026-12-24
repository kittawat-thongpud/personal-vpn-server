# Peregrine 1.0.0 • Phase 1

Owner authorization ends at Gate 1. No public release, main update or VPS operation.

- Base commit `f536226ed9264ec9c32eedd220a06a830ee56898` (server 0.1.1 and client 0.9.8). Clean detached worktree verified before creating `reforge/v1-peregrine`. Original worktree and untracked files left in place.
- Local `legacy/v0.x` and annotated tags `legacy-client-v0.9.8` (object c6c948cbaf77b961643267379a826d002db40853) and `legacy-server-v0.1.1` (d651fce8d4beab7786839fa3a5e37cbe6ee64729) all peel to the base. No tag push.
- Preflight. Metadata for both Android signing secrets exists. The public client-v0.9.8 ANDROID-SIGNATURE.txt SHA-256 is f3b001e35be832185f44fa115dccc3033cfbff0b7bb91f2cae819b7608abe896. Compare the CI private key entry certificate on trusted push only. Do not expose signing material or claim an install test until P4.
- Windows DPI. Probe GetDpiForWindow on every available monitor in a per-monitor-aware thread. If the hosted image lacks 96, 144 or 192, use isolated, ephemeral self-hosted interactive Windows sessions preconfigured at those DPIs. Measure each HWND again before UI Automation. No simulated substitute or untrusted PR on a privileged runner.
- Gate 1 pending. Future-phase jobs run baseline checks only until their respective implementation is authorized.
