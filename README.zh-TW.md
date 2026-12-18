# 映修 · Film Lab

[English](README.md) · [Français](README.fr.md) · **繁體中文** · [最新版本](https://github.com/tuolaji996/film-lab/releases/latest)

在自己的 Linux 電腦上用瀏覽器修復老電影。上傳影片後，先試修五秒，確認畫質再用同一份原片處理全片。預設會把 640×360 放大為 1920×1080。4:3 老電影則輸出 1440×1080，保留原始比例。

![映修完成五秒的 GPU 修復，佇列顯示 1080p 成品和預覽、下載、重新使用、刪除按鈕](docs/images/demo-zh-Hant.png)

*使用 Radeon RX 6900 XT 的 FSRCNNX 將五秒測試影片從 360p 放大至 1080p，佇列顯示實際成品。*

## Linux amd64 預建 GPU 映像

```bash
docker pull ghcr.io/tuolaji996/film-lab:gpu
```

依照 [Docker 指南](docs/docker.md#prebuilt-gpu-image) 選用 AMD、Intel、NVIDIA 或 Hyper-V GPU-PV 的啟動指令。宿主機需要對應驅動。[人像增強](docs/docker.md#optional-portrait-enhancement) 可另行安裝，限非商用。

## 快速開始

在 Linux x86-64 上準備 Git 和 Python 3。原生部署會使用 `uv`，若尚未安裝，啟動程式會透過 Python 的 `venv` 和 pip 安裝。系統若沒有 Nginx，程式會嘗試用 APT 下載並解壓至本機專案目錄。首次安裝需要網路，影片處理全程在本機執行。

```bash
git clone https://github.com/tuolaji996/film-lab.git
cd film-lab
./deploy.sh
```

開啟終端機顯示的網址。**預設只允許本機存取，並隨機選用可用連接埠。** 處理期間請保持終端機開啟，按 Ctrl+C 可停止服務。基本安裝使用 FFmpeg 降噪、銳化和放大，不需下載模型。

若想用 Docker Engine 與 Compose v2 在背景執行，請以有權使用 Docker 的一般使用者身分改跑 `./deploy.sh --docker`。在同一目錄執行 `docker compose down` 即可停止服務。詳見 [Docker 設定](docs/docker.md)。

## 修復老電影

1. 選擇 MP4、MOV、MKV 或 AVI 影片。保留「自動修復」、「1080p」和「試修 5 秒」，按「開始修復」。
2. 在佇列中預覽成果。如果已安裝「人像增強」，可用近距離特寫試修，比較人物移動時眼睛和嘴巴的變化。模型推測的細節可能改變五官。
3. 按「重新使用」，選「全片」後再次開始修復。完成後下載 MP4。「刪除」會停止任務，並移除伺服器上的任務檔案和匯出成品。裝置上的原始影片及已下載的副本會保留。

「進階設定」可指定已安裝的引擎、720p 或 4 倍輸出、試修 60 秒、開始秒數和儲存子資料夾。自動修復依序優先選用 FSRCNNX、SRMD、FFmpeg。若要利用前後畫格進行多幀修復，請手動選擇 RealBasicVSR。

## 區域網路與儲存位置

```bash
./deploy.sh --lan --port 8765 --data "$HOME/film-state" --output "$HOME/Videos/Restored"
```

- `--lan` 會選擇預設網路介面。若有多張網卡，可用 `--lan 192.168.1.50` 指定本機已配置的私有 IPv4 位址。在另一台裝置上開啟終端機顯示的 IP 與連接埠。省略 `--port` 可隨機選取，也可指定 1024 到 65535 之間的數字。
- 區域網路模式需要 OpenSSL。首次啟用時會建立帳號 `film`，產生的密碼存放在 `--data` 目錄的 `login.txt`。**只在可信任的區域網路使用。** Nginx 的 HTTP Basic 驗證不會加密傳輸內容。所有登入者都能查看、下載及刪除佇列中的影片，請勿直接公開到網際網路。
- `--data` 儲存上傳副本、登入資料和續跑進度，`--output` 儲存完成的 MP4。預設分別為 `./film-data` 及 `./exports`。請選用 `web/` 以外兩個可寫入的獨立目錄，彼此不可巢狀包含。請維持相同路徑，讓舊任務仍能找到成品。
- 每修復約一分鐘的影片就會儲存一次進度。請為上傳檔、暫存片段、完整 MP4 及 2 GiB 的保留空間預留容量。提高解析度後，即使經過壓縮，成品仍可能比原檔大。

## 顯示卡與虛擬化支援

| 環境 | 處理方式與實測範圍 |
| --- | --- |
| Linux x86-64 原生部署 | 已在 Ubuntu 26.04 測試 CPU 處理。部分 H.264 片源可用 VA-API 硬體解碼與縮放。 |
| Windows 11 主機、Hyper-V、Ubuntu 26.04 客體、AMD Radeon RX 6900 XT 16 GB | 已實測 GPU-PV。FSRCNNX 透過 D3D12 執行 OpenGL，SRMD 使用 NCNN 和實驗性的 Mesa Dozen Vulkan 運算。 |
| 其他支援 OpenGL 4.3 的顯示卡 | FSRCNNX 會檢查 EGL 或 GLX 硬體加速。其他顯卡型號、WSL 和 PCI 直通尚未驗證。SRMD 目前限定 RX 6900 XT。 |
| Docker Compose | 預設使用 CPU，可選 GPU 設定。Docker Engine 的 GPU 硬體端到端測試尚未完成。 |

Hyper-V 使用者請先安裝[配套的 AMD GPU-PV 驅動程式](https://github.com/tuolaji996/hyperv-linux-amd-gpu-pv)。使用 `--vulkan` 前請先確認 [GPU 編譯需求](gpu/README.md)。此方案透過 D3D12 運算，無須 ROCm。

| 選用參數 | 安裝內容 |
| --- | --- |
| `--gl` | 使用硬體 OpenGL 的 [FSRCNNX](glai/README.md)。Docker 下只啟用 OpenGL，包含 Hyper-V 環境。 |
| `--vulkan` | 原生部署會編譯 Dozen 和 [SRMD](ncnn/README.md)，並包含 `--gl`。Docker 下等同 `--gpu hyperv`。 |
| `--vsr` | [RealBasicVSR](vsr_vendor/README.md) 搭配 CPU 版 PyTorch。利用前後畫格修復，每幀可能耗時數秒。 |
| `--faces` | 使用 CPU 執行 YuNet 和 CodeFormer。**限非商用。** 請參閱[模型來源與授權](docs/models.md)。 |

參數可依需求搭配，例如個人非商用可執行 `./deploy.sh --gl --faces`。神經網路以低解析度影片為主，較大的輸入畫面可能先縮小再處理。請保留原片作為存檔。

### Docker 顯示卡與人像處理

執行 `./deploy.sh --docker --gpu` 自動偵測，也可指定 `--gpu hyperv`、`--gpu nvidia` 或 `--gpu dri`。程式會依序檢查 Hyper-V、NVIDIA、AMD 或 Intel 的 DRI 裝置。請先在主機安裝驅動程式。Hyper-V 預設需要 OpenGL 和 Vulkan，若只需 OpenGL，可改用 `./deploy.sh --docker --gl`。必要模型的推論測試失敗時，服務會停止啟動。NVIDIA 顯示卡需要 NVIDIA Container Toolkit。AMD 或 Intel 可透過 `FILM_RENDER_NODE` 指定裝置。詳見 [Docker 指南](docs/docker.md)。

個人非商用可執行 `./deploy.sh --docker --faces --face-threads 6`，讓 CodeFormer 最多使用 6 條 CPU 執行緒。這項設定只影響人像增強。預設值 `0` 會自動選擇執行緒數。原生和 Docker 部署都會遵守 CPU 親和性及 cgroup 配額限制。

## 自動壓縮

所有引擎都會輸出固定幀率的 H.264 MP4，採用 libx264、CRF 21、fast 預設及 yuv420p。若有音訊，會將第一條音軌編碼為 128 kb/s 雙聲道 AAC。其餘音軌、字幕和章節不會保留。

## 系統架構

```mermaid
flowchart TD
    UI["瀏覽器 · web/"] --> N["Nginx · gateway.py"]
    N --> Q["上傳與任務佇列 · server.py"]
    Q --> W["render.py"]
    W --> G["GPU 放大 · FSRCNNX / SRMD"]
    W --> C["CPU 修復 · FFmpeg / RealBasicVSR"]
    G --> F["選用人像增強 · CodeFormer"]
    C --> F
    F --> E["FFmpeg · H.264 MP4"]
    E --> D["預覽與下載 · /exports"]
```

[網頁介面](web/) 透過 [Nginx](gateway.py) 將任務交給 [FastAPI](server.py)，[修復程式](render.py) 依序處理每筆任務。Docker 的[儲存模組](storage.py) 將上傳檔案和續跑進度存入 `/data`，完成的影片放在 `/exports`。
