# ai-3d-video-maker

A Claude Code plugin that turns a text prompt into a 3D animated `.mp4` using
Fal.ai (default model: `minimax/h3-max/text-to-video`).

## Setup

1. Install [Claude Code](https://code.claude.com/docs) and [uv](https://docs.astral.sh/uv/getting-started/installation/).
   uv installs the Python dependency automatically on first run.
2. Create an API key at https://fal.ai/dashboard/keys and add credit.
   Generation is paid; check the current price on the model page before using it.
3. Set the key in the terminal you will start Claude Code from.

   Windows PowerShell:

       $env:FAL_KEY = "your-key"

   macOS / Linux:

       export FAL_KEY="your-key"

4. Start Claude Code with the plugin:

       claude --plugin-dir /path/to/ai-3d-video-maker

5. Run `/mcp` and check that the `video` server is connected.

Never write the key into any file in this folder.

## Use

    /ai-3d-video-maker:create-3d-video a baby dragon learning to fly over a village
    /ai-3d-video-maker:create-3d-video a robot chef making biryani, 8 seconds, 9:16

`/create-3d-video` also works if no other command has that name.
Videos are saved in `./videos/` inside your project.

## Settings (optional environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `VIDEO_OUTPUT_DIR` | `./videos` | Where files are saved |
| `FAL_VIDEO_MODEL` | `minimax/h3-max/text-to-video` | Fal model ID |

Another model may need different input fields. Edit `payload` in `server.py`
to match that model's API page.

## Troubleshooting

- **Server not connected:** run `uv --version`, then restart the terminal. The first start can be slow while uv downloads `mcp`.
- **FAL_KEY is not set:** set it in the same terminal before running `claude`.
- **401 or 403:** wrong key, or the account has no credit.
- **422:** the model rejected an input or the prompt.
- **Long wait or timeout:** ask Claude to resume the job. Do not generate again, or you may pay twice.
  Job details are only in the chat, so keep that session open.
