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

- Model weights and model license belong to the Qwen team.
- This repository does not redistribute model weights.
- Quantized GGUF builds referenced in the docs are from Unsloth's Hugging Face repository.

## NapCatQQ

- Project: <https://github.com/NapNeko/NapCatQQ>
- NapCat is a separate QQ protocol adapter. This repository does not redistribute it.
- Follow NapCat's own license and QQ terms when installing and using it.

## llama.cpp

- Project: <https://github.com/ggerganov/llama.cpp>
- Used optionally for the DeepSeek-R1-8B backend.
- Not redistributed in this repository.

## faster-whisper / yt-dlp / imageio-ffmpeg

- Used by `qq-bot/bilibili_video.py` for local Bilibili video transcription and frame extraction.
- Each project retains its own license; they are installed separately via `qq-bot/requirements.txt`.

## DeepSeek-R1-8B

- Optional fallback model. Its weights and license belong to DeepSeek.
- Not redistributed in this repository.

## Qwen4-VL / vision components

- The `mmproj-F16.gguf` visual encoder is part of the model distribution referenced in the setup docs and is not included in this repository.
