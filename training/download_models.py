"""Downloads, once, the exact model versions the notebooks use (about 8 GB).

  training/.venv/Scripts/python.exe training/download_models.py

Only weights in the safetensors format are downloaded (a format that cannot run code), with the
configuration and tokenizer files. Afterwards the notebooks run without a network connection.
"""

from __future__ import annotations

import os
import time

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
os.environ["HF_HUB_VERBOSITY"] = "error"

from huggingface_hub import snapshot_download
from huggingface_hub.errors import HfHubHTTPError

MODELS = {
    # notebook 12
    "FacebookAI/xlm-roberta-base": "e73636d4f797dec63c3081bb6ed5c7b0bb3f2089",
    "jhu-clsp/mmBERT-base": "8d0096e8bc0b8ea3567ca50e196c5ea553ad8e1b",
    # notebooks 11 and 13
    "ibm-granite/granite-embedding-97m-multilingual-r2": "d0638e6c9b1f30388df3fd3187951b547c422883",
    "intfloat/multilingual-e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    "BAAI/bge-m3": "9a0624b896d81da7492a910ffa53731274b6cf3d",
    "Qwen/Qwen3-Embedding-0.6B": "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3",
    "hindsight-ai/hs-rerank-1": "6bc7caf42bfcd5873ed76309cd0785cb1f550f51",
    "BAAI/bge-reranker-v2-m3": "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e",
}
NOT_NEEDED = ["*.bin", "*.pt", "*.h5", "*.msgpack", "*.ot", "*.onnx", "*.onnx_data", "onnx/*",
              "openvino/*", "*.png", "*.jpg", "*.jpeg", "*.gif", "assets/*", "imgs/*"]


def download(name: str, revision: str) -> None:
    for _ in range(10):
        try:
            snapshot_download(name, revision=revision, ignore_patterns=NOT_NEEDED)
            print(f"ready: {name}", flush=True)
            return
        except HfHubHTTPError as error:
            if error.response is None or error.response.status_code != 429:
                raise
            print(f"too many requests, waiting two minutes ({name})", flush=True)
            time.sleep(120)
    raise RuntimeError(f"still refused after several tries: {name}")


if __name__ == "__main__":
    for model_name, model_revision in MODELS.items():
        download(model_name, model_revision)
    print("all models are ready")
