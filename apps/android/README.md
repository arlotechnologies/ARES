# ARES Android preview

Run from the repository root in PowerShell. Install Python 3.11+, Node.js, JDK 17 or later, Android SDK platform 35 and build tools 35.0.0. Set ANDROID_HOME if the SDK is outside the standard Windows location. Install the UI dependencies once with `npm --prefix apps/ui ci`.

```powershell
# Install SDK CMake 3.22.1 and NDK 28.2.13676358 first
New-Item -ItemType Directory -Force dist
git clone --depth 1 --branch v1.7.6 https://github.com/ggml-org/whisper.cpp.git dist/whisper
curl.exe -fL https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-tiny.bin -o dist/tiny.bin
& ./apps/android/native.ps1
$env:ARES_STORE_PASS = Read-Host 'Signing password' -MaskInput
python apps/android/build.py
```

The build creates `dist/android/ARES.apk`. Keep a secure backup of the generated preview.keystore and password for updates. Set ARES_KEYSTORE to use a separate signing key. Never commit these files.

This standalone preview shares the React orb, styles, themes, Python wake pattern and compatible provider catalog with Windows. The build exports provider metadata without credentials. Android handles speech services, encrypted API key storage and device intents. The app does not run the Windows Python engine.

Tap the orb or Speak. Try “what time is it”, “open camera”, “play jazz on YouTube”, “timer for 5 minutes”, “remember buy milk” and “read my notes”. Device command matching is mainly English. Select a provider and enter an available chat model ID and your own API key in Settings for other questions. Chat sends recent messages and notes to that provider. Android speech recognition may use the network. History and notes use local WebView storage.

## Preview 2

Enable the microphone and start hands-free mode while ARES is open. Say “Hey ARES” with your phone unlocked. The foreground service processes speech locally with Whisper tiny and consumes extra battery. Stop it from the notification. Reopen ARES after a restart. Allow display over other apps for the caption orb.

Try “open YouTube and search Hi Nana song” followed by “play it”. Optional Accessibility access lets ARES inspect supported screens and operate controls. Review WhatsApp and Gmail drafts before saying “confirm send”. If the recipient or content cannot be verified, finish manually. Screen labels vary by app version and language. Mobile data opens system controls. Brightness and flashlight require additional permissions.

Use “ask the team” with a configured online model for multiple passes on a question. Offline transcription works independently of cloud chat. Windows connectors and desktop file operations remain desktop-only.
