# Security

## Scope and trust boundary

The CLI processes explicitly selected local files using an external FFmpeg executable. It uses no HTTP requests, service credentials, browser cookies, hidden scripts, or telemetry. It does not install dependencies or modify the operating system.

- Use a maintained FFmpeg build from a trusted source. FFmpeg parses media containers and can have security vulnerabilities. This wrapper is not a sandbox and cannot make untrusted or corrupted media safe.
- Restrict inputs to files you have rights to use. The CLI forces a supported local-file demuxer and a file-only FFmpeg protocol whitelist to avoid accidentally treating a URL or playlist as source input. Only fixed filters are constructed; paths are passed as individual subprocess arguments rather than executed as shell code.
- Batch manifests cannot supply commands, FFmpeg flags, network URLs or absolute paths. All resolved batch paths must stay inside the manifest directory. Keep source and output directories under your own control: path validation is not intended to defend against an adversary changing directories or links concurrently.
- The default renderer stages output in a temporary directory and creates the finished destination with a non-overwriting hard link. It refuses to modify the source. `--overwrite` explicitly permits replacing existing output files; use it carefully. A filesystem that cannot create hard links will fail safely rather than replace an existing file.
- Inherited file metadata and chapters are not copied. This is not a complete anonymization tool: visible content, subtitles embedded as pixels, speech, and other information in video/audio can reveal private details.
- No resource sandbox is provided. Batch duration and count are bounded, but a very large or malicious file could consume substantial CPU, RAM or storage. Use trusted media, keep an eye on available disk space and interrupt an encode if needed.
- `--ffmpeg` selects an executable, so only point it to software you trust.

## Reporting a vulnerability

Use the repository's private vulnerability reporting feature (if enabled) to report security-sensitive problems. For other bugs, open an issue with synthetic or non-sensitive test data. Never include API keys, cookies, account identifiers, private media or personally identifiable information.
