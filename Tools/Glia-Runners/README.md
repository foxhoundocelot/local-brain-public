# Glia plugin runners (Dec 8)

A runner here is picked by a recipe in `Panel\glia\recipes\` exactly like the built-in ones in `Tools\Glia-Worker.ps1`.

- `<runner>.ps1` defines `function Run-Plugin($jj, $out)` and returns an exit code (0 = done). It runs inside
  Glia-Worker.ps1, so `Say`, `Prog`, `Start-Logged`, `Add-ToolLog`, `$Work`, `$Ffmpeg` and `$Blender` are there to use.
- Every `Tools\Glia-Runners\<runner>.*` file (helper .py scripts too) goes into the pack as `tools\runners\`.
- Files written to `$out` come back to the hub as the part's result.
- A panel part can add fields to job.json: `GLIA_PACK_HOOKS['<runner>'] = fn(part, job, jj, zipfile, pc)`.
- Never take a command line from a recipe: read the checked values in `$jj.params` / `$jj.args`.
