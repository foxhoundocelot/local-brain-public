# Model placement across the cluster (plan, waiting for Owner's OK)

Written 2026-11-14 ~07:10 by Claude. Owner said yes to every model on the shortlist, spread by hardware, with duplicates where parallel work helps. **Nothing downloads until he OKs this file list.** Sizes are the real file sizes on Hugging Face today (GiB).

## Dell T5610 (hub): P40 24 GB, M40 12 GB, GTX 1660 Super 6 GB, 64 GB RAM, C: 612 GB free

| Job | File (repo) | Size | Runs on |
|---|---|---|---|
| Coder, everyday | `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf` (unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF) | 17.3 | M40 + system RAM (same layout as today's chat model) |
| Coder, hard | `Qwen3.6-27B-Q4_K_M.gguf` (unsloth/Qwen3.6-27B-GGUF) | 15.7 | Both Teslas, when ComfyUI is idle |
| Lore / writing | `gemma-4-31B-it-Q4_K_M.gguf` (unsloth/gemma-4-31B-it-GGUF) | 17.1 | Both Teslas, or the P40 |
| 3D test | TRELLIS.2-4B, all files (microsoft/TRELLIS.2-4B, MIT) | 15.1 | P40 (may not run on driver 551.61: test) |
| 3D test | Pixal3D int8 + its two VAEs + DINO encoder (Comfy-Org/Pixal3D) | 8.3 | P40 (test; int8 may need a newer card) |
| Sound for video | MMAudio large 44k v2 + synchformer + VAE + CLIP, **fp32** set (Kijai/MMAudio_safetensors) | 9.5 | P40 (fp32 because the P40 is slow at fp16) |
| Sound effects | `stable-audio-open-1.0.safetensors` (Comfy-Org/stable-audio-open-1.0) | 4.5 | GTX 1660 Super |
| Video transcripts | `ggml-large-v3-q5_0.bin` (ggerganov/whisper.cpp) | 1.0 | CPU / 1660, night shift |
| Meaning search | `Qwen3-Embedding-0.6B-Q8_0.gguf` (Qwen/Qwen3-Embedding-0.6B-GGUF) | 0.6 | CPU / 1660 |
| **Subtotal** | | **89** | |

## HP Z440 (Cortex): M40 12 GB (now WDDM), 32 GB RAM. Unity comes first

| Job | File | Size | Why here |
|---|---|---|---|
| Second coder lane | `Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf` (duplicate) | 17.3 | Two code jobs at once; spills into its 32 GB RAM |
| Writer lane | `gemma-4-12b-it-Q6_K.gguf` (unsloth/gemma-4-12b-it-GGUF) | 9.1 | Fits wholly on the 12 GB M40, so it is quick |
| Video transcripts | `ggml-large-v3-q5_0.bin` (duplicate) | 1.0 | Long video batches overnight while the M40 is idle |
| **Subtotal** | | **27.4** | Store on a JBOD volume, not C: |

Needs first: the M40 back in TCC mode, and the M40 chat node from the Cortex spec.

## AM5 media PC: RTX 5060 8 GB, 32 GB DDR5 (the video card)

| Job | File | Size |
|---|---|---|
| Video, quick (text or picture to video) | `wan2.2_ti2v_5B_fp16.safetensors` + `wan2.2_vae.safetensors` (Comfy-Org/Wan_2.2_ComfyUI_Repackaged) | 10.6 |
| Video text encoder (shared) | `umt5_xxl_fp8_e4m3fn_scaled.safetensors` (same repo) | 6.3 |
| Video, best (picture to video) | `Wan2.2-I2V-A14B-HighNoise-Q4_K_M.gguf` + `LowNoise-Q4_K_M.gguf` (QuantStack/Wan2.2-I2V-A14B-GGUF) + `wan_2.1_vae.safetensors` | 18.2 |
| 4-step speed-up for it | `Wan2.2-I2V-A14B-4steps-lora-rank64-Seko-V1` high + low (lightx2v/Wan2.2-Lightning) | 2.3 |
| Music | `ace_step_1.5_turbo_aio.safetensors` (Comfy-Org/ACE-Step-1.5) | 9.3 |
| Fast writer lane | `gemma-4-12b-it-Q4_K_M.gguf` (duplicate family) | 6.6 |
| **Subtotal** | | **53.3** |

Needs the ComfyUI-GGUF custom node for the 14B video files.

## MSI GE76: RTX 3060 6 GB, 32 GB, night shift only, runs hot

| Job | File | Size |
|---|---|---|
| Music (second lane) | `ace_step_1.5_turbo_aio.safetensors` (duplicate) | 9.3 |
| Sound effects (second lane) | `stable-audio-open-1.0.safetensors` (duplicate) | 4.5 |
| **Subtotal** | | **13.8** on D: |

No video here: 6 GB plus the heat.

## Others

- **Surface (Arm, 16 GB):** keeps Gemma 4 E4B and Qwen3 8B. Nothing new.
- **Shop laptop (SHOP-LAPTOP):** on hold until its graphics card is checked; then a small offline coder for the shop.
- **Dell m15 R1 (RTX 2060), once built:** utility lane (transcripts, upscaling, BioCLIP 2 species ID).
- **BioCLIP 2** comes with `Get-Reference-Archives.bat`.

**Total ≈ 183 GB across the cluster** (about 32 GB of it duplicates).

## Still to look up before naming a file

A larger vision model for boards and schematics (P40), a pixel-art add-on for 16-bit sprites, and an upscaler. OpenSCAD/CadQuery need no model.

## After the OK

One download script per PC (resumable, checks sizes, skips what is there), run by Owner or pushed through Neuron's signed `node_run`. Then the swap rules (which model loads for which job) go into Local-Brain's routing as a Fable design pass.
