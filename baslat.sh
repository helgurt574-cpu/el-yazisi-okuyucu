#!/usr/bin/env bash
# El Yazısı Okuyucu penceresini açar. İnternet gerekmez.
cd "$(dirname "$(readlink -f "$0")")"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 GRADIO_ANALYTICS_ENABLED=False
export OCR_SURUM="${OCR_SURUM:-8bit}"  # varsayılan 8-bit; başka sürüm için: OCR_SURUM=tam ./baslat.sh
exec .venv/bin/python masaustu.py  # tarayıcıda açılan eski sürüm: .venv/bin/python uygulama.py
