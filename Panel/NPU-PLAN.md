# Snapdragon NPU plan (the Surface, ARM-LAPTOP)

Written 12 Nov 2026, 03:10, while you slept. This is a plan to try out, not something built yet.

## What the Surface has

- Snapdragon X Elite X1E-80-100, 16 GB shared memory (CPU, GPU and NPU all use the same RAM, about 135 GB/s).
- Hexagon NPU, 45 TOPS. Today it does nothing for Local-Brain. LM Studio runs its chat on the CPU cores at about **5 tok/s** (its Neuron card).

## The honest picture (Nov 2026)

1. **LM Studio, llama.cpp and Ollama still don't use the NPU** for normal GGUF chat. That is why the Surface is slow today.
2. The NPU only works through runtimes made for it: **Microsoft Foundry Local** (QNN), **Qualcomm GenieX** (Sept 2026, Qualcomm's own) and **Nexa SDK**. All three can serve an OpenAI-style endpoint, the same kind Neuron already talks to.
3. **The ceiling is memory speed, not TOPS.** A 7-8B model is reported at about 10 tok/s on the NPU, and the X Elite's NPU is comfortable up to about 4B models. So the Surface will never be a big chat machine. Its strengths are *small models, low power, always on*: a laptop on a charger drawing a few watts.

## Where it fits in Local-Brain

| Job | Today | On the Surface's NPU | Worth it? |
|---|---|---|---|
| Light chat questions | Dell M40 (Qwen3 30B), MSI/5060 | Phi-4-mini or Qwen3 4B, small and quick | Yes: takes light chat off the Dell when it's busy |
| "Is this answer fine?" judge (Local first) | Rules, then Haiku through the API | A 3-4B model as a free first judge | Yes: saves Haiku calls |
| Embeddings (memory/library search) | none | Foundry/Nexa embedding models | Later, when Library search is built |
| Speech to text (talking to Local-Brain) | none | Whisper on the NPU | Later, nice to have |
| Picture check (vision) | 1660 Super, Qwen3-VL 4B | Qwen3-VL 4B on the NPU (Nexa/GenieX) | Maybe: would free the 1660 for Unity and Blender |
| Big chat, code, pictures, 3D | Dell, MSI, 5060 | no | No |

## Steps (each one is small, stop when it stops being worth it)

**Step 1: Foundry Local (about 20 minutes, no code).**
1. On the Surface, update Windows and the Qualcomm NPU driver (Foundry needs NPU driver 30.0.140 or later; current builds want the 2026 driver).
2. `winget install Microsoft.FoundryLocal`, then `foundry model run phi-4-mini`. It picks the NPU version by itself.
3. Pin the port (`foundry service set --port 5273`, or whatever its CLI says now) and check `http://127.0.0.1:5273/v1/models`.
4. Note the tok/s. **Pass mark: over 12 tok/s on light questions**, more than twice the LM Studio CPU speed.

**Step 2: let Neuron use it (I build this, about an hour).**
- A new engine `"foundry"` in the Surface profile: OpenAI-style like LM Studio, but started with `foundry service start` and checked at `/v1/models`.
- Foundry and GenieX listen on 127.0.0.1 only, so Local-Brain can't reach them directly. Neuron 1.7 gets a small **pass-through**: it forwards chat on the network port (as LM Studio does today) to the local NPU server. No firewall changes beyond the one Neuron already has.
- The Surface card then shows both: "Chat (CPU, LM Studio)" and "Chat (NPU, Foundry)". Local-Brain sends light questions to the NPU one.

**Step 3: GenieX (Qualcomm's own, newer).** Its server runs GGUF models with Hexagon (HTP) kernels plus Qualcomm AI Hub models, OpenAI-compatible on port 18181. Try Qwen3-4B Q4_0 (the format with the best NPU support). If it beats Foundry, switch the role to it; Neuron doesn't care which one is behind the port.

**Step 4: free judge.** Point Local-first's judge at the Surface's NPU model before Haiku: rules, then the NPU judge (free), then Haiku only when the NPU judge is unsure or offline.

**Step 5 (only if step 3 is fast): vision.** Qwen3-VL 4B on the NPU for picture checks, so the 1660 is left for Unity and Blender.

## What I'd skip

- Nexa SDK's NPU models need an account and an access token. It's worth a look only if Foundry and GenieX both fall short.
- Anything bigger than about 8B on the Surface: it fits in 16 GB but crawls.

## Sources

- Microsoft Foundry Local docs (OpenAI-compatible service, QNN execution provider, Qualcomm NPU driver note): https://learn.microsoft.com/en-us/azure/ai-foundry/foundry-local/concepts/foundry-local-architecture and https://learn.microsoft.com/en-gb/azure/ai-foundry/foundry-local/reference/reference-cli
- Qualcomm GenieX (OpenAI-compatible server, HTP kernels, Q4_0 advice, port 18181): https://github.com/qualcomm/geniex and https://geniex.aihub.qualcomm.com/en/resources/faq
- Nexa SDK (NPU builds for Windows arm64, token needed): https://github.com/NexaAI/nexa-sdk
- Reality checks on NPU LLM speed: https://www.buildmvpfast.com/blog/npu-local-ai-development-reality-check-2026 and https://www.digitalapplied.com/blog/ai-pc-npu-copilot-plus-local-ai-2026-buyers-guide
- llama.cpp/Ollama not using the NPU (Jul 2026): https://www.promptquorum.com/prompt-bites/best-npu-copilot-pc-local-llm
