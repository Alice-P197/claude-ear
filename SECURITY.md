# Security policy

## Reporting a vulnerability

Please report suspected vulnerabilities privately through GitHub Security Advisories:

1. Open the repository's **Security** tab.
2. Choose **Report a vulnerability**.
3. Include reproduction steps, affected versions, expected behavior, and relevant logs.

Do not publish credentials or private recordings in an issue or pull request.

## Sensitive-device behavior

claude-ear can access or create the following sensitive local resources:

- Microphone and loopback audio
- Screen capture
- Camera frames
- Speech and song metadata
- Voice embeddings
- Temporary WAV, MP3, PNG, and JPG files

Only start listening or capture tools when the owner and other affected people have consented. Use `python ear.py off` to stop the daemon. Use `python ear.py clear` to remove recordings, transcripts, logs, and the read pointer; this command intentionally keeps `data/voiceprints.json`.

To remove everything:

```powershell
python ear.py off
Remove-Item -Recurse -Force .\runtime, .\data
Remove-Item -Recurse -Force .\vendor
Remove-Item -Recurse -Force .\claude-ear-vendor-win64.zip
```

Before redistribution, review `.gitignore`, remove local `data/`, `runtime/`, and `vendor/` directories, and rotate any unrelated credentials or API tokens present on the machine.

## Network behavior

- `say` sends text to Microsoft Edge TTS.
- `music` and `identify` send audio fingerprints to Shazam.
- Installation downloads dependencies and models from npm and GitHub Releases.

No secret should be embedded in source files, logs, screenshots, or model/voiceprint directories.

## Supply-chain expectations

- Python dependencies are version-pinned in `requirements.txt`.
- The Windows vendor package is checked with an expected SHA-256 digest.
- npm fallback installation uses an exact `sherpa-onnx-node` version.
- Maintainers should review dependency and model changes, regenerate the vendor archive digest, and run syntax/safety checks before publishing a release.
