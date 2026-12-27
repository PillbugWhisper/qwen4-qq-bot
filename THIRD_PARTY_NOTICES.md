# Third-Party Notices

This repository's own code is licensed under the MIT License (see `LICENSE`).
It integrates with, but does not redistribute, the projects and models below.

## Strata

- Project: <https://github.com/Niko1221/Strata>
- License: MIT
- Copyright: 2026 Niko1221 and the Strata contributors
- Files in this repository:
  - `qwen4/strata_tokenizer.py` — vendored tokenizer implementation; see the header note in that file.
  - `qwen4/make_uniform_profile.py` — small helper for generating a uniform expert profile (not upstream code).
- The full MIT text is included at `qwen4/STRATA-LICENSE`.

## Qwen4 / Qwen4-35B-A3B

- Model: <https://huggingface.co/Qwen/Qwen4-35B-A3B>
- Model weights and model license belong to the Qwen team.
- This repository does not redistribute model weights.
- Quantized GGUF builds referenced in the docs are from Unsloth's Hugging Face repository: <https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF> (the model page identifies the license as Apache-2.0).

## NapCatQQ

- Project: <https://github.com/NapNeko/NapCatQQ>
- NapCat is a separate QQ protocol adapter. This repository does not redistribute it.
- Follow NapCat's own license and QQ terms when installing and using it. Its repository does not expose a GitHub-detected license in the API at the time of writing; consult the repository directly before redistribution.

## OneBot 11

- Specification: <https://github.com/botuniverse/onebot-11>
- This project implements a minimal OneBot 11 HTTP client/server integration for QQ messages. OneBot is a community specification, not a bundled runtime.

## llama.cpp

- Project: <https://github.com/ggml-org/llama.cpp>
- License: MIT
- Used optionally for the DeepSeek-R1-8B backend.
- Not redistributed in this repository.

## faster-whisper / yt-dlp / imageio-ffmpeg

- Used by `qq-bot/bilibili_video.py` for local Bilibili video transcription and frame extraction.
- faster-whisper: <https://github.com/SYSTRAN/faster-whisper> (MIT)
- yt-dlp: <https://github.com/yt-dlp/yt-dlp> (Unlicense)
- imageio-ffmpeg: <https://github.com/imageio/imageio-ffmpeg> (BSD-2-Clause)
- They are installed separately via `qq-bot/requirements.txt`; their binaries and models are not redistributed in this repository.

## DeepSeek-R1-8B

- Optional fallback model: <https://huggingface.co/deepseek-ai/DeepSeek-R1-0528-Qwen3-8B>
- Its weights and license belong to DeepSeek.
- Not redistributed in this repository.

## Qwen4-VL / vision components

- The `mmproj-F16.gguf` visual encoder is part of the model distribution referenced in the setup docs and is not included in this repository.

## Other Python dependencies

- `Pillow`, `numpy`, `regex`, and other packages listed in `qwen4/requirements.txt` are installed from PyPI and retain their respective licenses.
- `qwen4/strata_tokenizer.py` is derived from Strata's tokenizer implementation; see the Strata section and `qwen4/STRATA-LICENSE`.
