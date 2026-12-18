"""One-time conversion of the hash-pinned, legacy OpenMMLab model to PyTorch zip."""
import hashlib
from pathlib import Path
import tempfile
import urllib.request

import torch

URL = ('https://download.openmmlab.com/mmediting/restorers/real_basicvsr/'
       'realbasicvsr_c64b20_1x30x8_lr5e-5_150k_reds_20211104-52f77c2c.pth')
SHA256 = '52f77c2c835aaa3fe675b3959b2f85010a6c6f63f77f7e279394646e55a4e376'
# Byte-for-byte output for the pinned CPU PyTorch wheel and serialization filename.
EMA_SHA256 = '0c7256093e7a05030c4c64c38ab074d0365046721281d33a869c1558ddc37e4e'
ROOT = Path(__file__).resolve().parent.parent / "models"


def convert(path):
    with path.open("rb") as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != SHA256:
            raise ValueError("incorrect RealBasicVSR checkpoint")
        f.seek(0)
        # This exact 2021 checkpoint predates ZIP. Extract only the EMA generator.
        sd = torch.load(f, map_location="cpu", weights_only=False)['state_dict']
    ema = {k.removeprefix('generator_ema.'): v for k, v in sd.items()
           if k.startswith('generator_ema.')}
    ROOT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT) as directory:
        staged = Path(directory) / "realbasicvsr_ema.pt"
        torch.save(ema, staged)
        with staged.open("rb") as archive:
            if hashlib.file_digest(archive, "sha256").hexdigest() != EMA_SHA256:
                raise ValueError("unexpected EMA archive, check the pinned PyTorch CPU version")
        staged.replace(ROOT / staged.name)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "weights.pth"
        urllib.request.urlretrieve(URL, path)
        convert(path)
