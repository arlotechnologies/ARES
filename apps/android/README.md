# ARES Android preview

Run from the repository root in PowerShell. Install Python 3.11+, Node.js, JDK 17 or later, Android SDK platform 35 and build tools 35.0.0. Set ANDROID_HOME if the SDK is outside the standard Windows location. Install the UI dependencies once with `npm --prefix apps/ui ci`.

```powershell
$env:ARES_STORE_PASS = Read-Host 'Signing password' -MaskInput
python apps/android/build.py
```

The build creates `dist/android/ARES.apk`. Keep a secure backup of the generated preview.keystore and password for updates. Set ARES_KEYSTORE to use a separate signing key. Never commit these files.

This standalone preview shares the React orb, styles, themes, Python wake pattern and compatible provider catalog with Windows. The build exports provider metadata without credentials. Android handles speech services, encrypted API key storage and device intents. The app does not run the Windows Python engine.

Tap the orb or Speak. Try “what time is it”, “open camera”, “play jazz on YouTube”, “timer for 5 minutes”, “remember buy milk” and “read my notes”. Device command matching is mainly English. Select a provider and enter an available chat model ID and your own API key in Settings for other questions. Chat sends recent messages and notes to that provider. Android speech recognition may use the network. History and notes use local WebView storage.

Background wake, local Whisper, the Windows connectors, desktop file operations and multi-agent workflows are outside this preview.
