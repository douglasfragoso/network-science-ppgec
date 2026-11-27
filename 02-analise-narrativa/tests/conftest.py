"""Poe a pasta da etapa no caminho, para os testes importarem os modulos (svo_utils, preprocessing_utils...)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
