"""Exporterar embeddingmodellerna till ONNX, så att servern klarar sig utan torch.

Kör:  uv run brf-mcp-export [--modeller kblab,kblab-q8]

Kräver beroendegruppen `export` (torch, sentence-transformers och onnx), som uv
installerar som standard lokalt. Servern och indexeringen behöver bara resultatet:

    <modellkatalog>/<nyckel>/model.onnx        (+ model.onnx_data för stora modeller)
    <modellkatalog>/<nyckel>/tokenizer.json
    <modellkatalog>/<nyckel>/brf_modell.json   pooling, maxlängd, dimension

Modeller med `kvantiserad=True` kvantiseras dynamiskt till int8: ungefär en fjärdedel
av storleken och snabbare på CPU, med något sämre vektorer (se README, Utvärdering).
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

from . import semantic


def exportera(key: str, utskrift=print) -> Path:
    """Exporterar modellen `key` till modellkatalogen och returnerar dess katalog."""
    try:
        import torch
        from sentence_transformers import SentenceTransformer
    except ImportError as e:
        raise RuntimeError(
            "ONNX-modellen saknas och exporten kräver torch och sentence-transformers: "
            "kör `uv sync --group export` (ingår som standard lokalt)."
        ) from e

    cfg = semantic.MODELLER[key]
    mal = semantic.modellkatalog(key)
    utskrift(f"  Exporterar {cfg.namn} till ONNX ({mal}) …")
    m = SentenceTransformer(cfg.namn, device="cpu")
    pool = m[1]
    pooling = getattr(pool, "pooling_mode", None) or pool.get_pooling_mode_str()
    if isinstance(pooling, (list, tuple)):
        pooling = pooling[0] if len(pooling) == 1 else "+".join(pooling)
    if pooling not in ("mean", "cls"):
        raise RuntimeError(f"Pooling '{pooling}' stöds inte ({cfg.namn}).")
    tok = m.tokenizer
    meta = {
        "namn": cfg.namn,
        "pooling": pooling,
        "max_seq_length": min(m.max_seq_length, cfg.max_tokens or m.max_seq_length),
        "dim": (getattr(m, "get_embedding_dimension", None) or m.get_sentence_embedding_dimension)(),
        "pad_token": tok.pad_token,
        "kvantiserad": cfg.kvantiserad,
    }

    exempel = tok(["en kort mening", "en något längre mening om bostadsrätter"],
                  padding=True, return_tensors="pt")
    namn = [n for n in ("input_ids", "attention_mask", "token_type_ids") if n in exempel]
    transformer = m[0].auto_model.eval()

    class Inpackad(torch.nn.Module):
        """Positionella argument in, last_hidden_state ut (pooling görs i semantic.py)."""

        def __init__(self):
            super().__init__()
            self.m = transformer

        def forward(self, *args):
            return self.m(**dict(zip(namn, args))).last_hidden_state

    dyn = {n: {0: "batch", 1: "token"} for n in [*namn, "last_hidden_state"]}
    ny = mal.with_name(mal.name + ".tmp")
    shutil.rmtree(ny, ignore_errors=True)
    ny.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp, torch.no_grad():
        fp32 = Path(tmp) / "model.onnx"
        torch.onnx.export(
            Inpackad(), tuple(exempel[n] for n in namn), str(fp32), dynamo=False,
            input_names=namn, output_names=["last_hidden_state"], dynamic_axes=dyn,
            opset_version=18,
        )
        _samla_extern_data(fp32)  # modeller över 2 GB: vikterna i model.onnx_data
        stor = (Path(tmp) / "model.onnx_data").exists()
        if cfg.kvantiserad:
            from onnxruntime.quantization import QuantType, quantize_dynamic

            quantize_dynamic(fp32, ny / "model.onnx", weight_type=QuantType.QInt8,
                             use_external_data_format=stor)
        else:
            for f in Path(tmp).glob("model.onnx*"):
                shutil.copy(f, ny / f.name)
        tok.save_pretrained(tmp)
        shutil.copy(Path(tmp) / "tokenizer.json", ny / "tokenizer.json")
    (ny / "brf_modell.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    shutil.rmtree(mal, ignore_errors=True)
    ny.rename(mal)
    return mal


def _samla_extern_data(path: Path) -> None:
    """torch lägger vikterna för stora modeller i en fil per tensor: samla dem i en."""
    if not any(f.name != path.name for f in path.parent.iterdir()):
        return
    import onnx

    modell = onnx.load(str(path))
    for f in path.parent.iterdir():
        if f != path:
            f.unlink()
    onnx.save_model(modell, str(path), save_as_external_data=True,
                    all_tensors_to_one_file=True, location="model.onnx_data")


def main() -> None:
    import argparse

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--modeller", default=semantic.vald_modell(),
                    help=f"Kommaseparerade modeller ({', '.join(semantic.MODELLER)}).")
    args = ap.parse_args()
    for key in (m.strip() for m in args.modeller.split(",") if m.strip()):
        if key not in semantic.MODELLER:
            ap.error(f"okänd modell '{key}'")
        try:
            d = exportera(key)
        except Exception as e:
            sys.exit(f"✗ {key}: {e}")
        storlek = sum(f.stat().st_size for f in d.iterdir()) / 1e6
        print(f"✓ {key}: {d} ({storlek:.0f} MB)")


if __name__ == "__main__":
    main()
