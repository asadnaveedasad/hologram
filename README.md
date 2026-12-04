# Hologram AR

Turn any 3D model (`.glb`, `.gltf`, `.obj`) or picture (`.png`, `.jpg`, `.webp`) into a glowing,
dotted, holographic shape — then morph from one shape to the next and place it in your room with AR.

Runs in the phone browser — nothing to install. Works on GitHub Pages.

## Features

- **Add models or pictures** with the **＋ Add** button (you can pick several at once). Every file becomes a shape tab.
- **◀ / ▶** morph the dots into the previous / next shape. Tap any tab to jump to it. **Auto play** runs through all shapes.
- Dots keep the **real texture colours and detail** of the model or picture (Settings → *Original colors*, *Texture detail*).
- **Front grid** dot layout (the "projected grid" hologram look) or **Full 360°**.
- Glow / bloom, flicker, glitch slices, projector base, size and height controls.
- **AR camera on start** (Android): the app opens with a *Start AR camera* screen — one tap turns the camera on.
  Move the phone to find the floor, tap → the hologram is **placed and locked** there (WebXR anchor),
  so it stays fixed while you walk around or turn the phone. Use **📍 Move** to pick a new spot,
  **↻ Turn** to rotate it, **− / ＋** to resize, **Exit AR** to close the camera.

## AR requirements

| Phone | Works? |
| --- | --- |
| Android + Chrome + *Google Play Services for AR* (ARCore) | ✅ full AR (walk around it) |
| Android phone **without** ARCore | ✅ *Camera mode*: camera + gyroscope — the hologram stays put when you turn the phone (walking is not tracked) |
| iPhone / iPad (Safari) | Viewer only — Safari does not support WebXR AR yet |
| Desktop browser | Viewer only (drag & drop files onto the page) |

AR needs **HTTPS** — GitHub Pages gives you that automatically.

## Put it on GitHub Pages (5 minutes)

1. Go to <https://github.com/new>, name the repository `hologram-ar`, choose **Public**, click **Create repository**.
2. On the new repository page click **uploading an existing file**.
3. Unzip `hologram-ar.zip` on your computer, open the folder, press **Ctrl + A** to select all files and
   drag them into the upload box (or click *choose your files* and select them all). There are no folders to
   upload — every file sits at the top level. Click **Commit changes**.
4. Open **Settings → Pages**. Under *Build and deployment* choose **Deploy from a branch**, branch **main**,
   folder **/ (root)**, then **Save**.
5. Wait 1–2 minutes. Your app is live at **`https://YOUR-USERNAME.github.io/hologram-ar/`**.
   Open that link on your phone (Chrome), then use *Add to Home screen* to get an app icon.

## Load your own models automatically

(Optional) Create a `models/` folder in the repository, put model files in it and list them in `models/models.json`:

```json
[
  { "name": "Sofa", "url": "models/sofa.glb" },
  { "name": "Logo", "url": "models/logo.png" },
  "robot.glb"
]
```

They load every time the app opens (instead of the two demo shapes).
You can also open a single model directly: `https://YOUR-USERNAME.github.io/hologram-ar/?model=models/sofa.glb`
(several: separate the URLs with commas).

## Tips

- `.glb` (one file) works best. For a `.gltf` with separate `.bin` / texture files, select all of them together.
- Draco- and Meshopt-compressed GLB files are supported.
- Very large models on a phone: lower **Settings → Dots** (e.g. 20 000).
- Picture with a transparent background (PNG) → only the visible part becomes dots.

## Blender add-on

`hologram_dots_fx.py` is the matching Blender add-on for rendering the same effect
in Blender (Edit → Preferences → Add-ons → Install from Disk).

## Tech

Plain HTML + JavaScript modules, [three.js](https://threejs.org) 0.170 loaded from the jsDelivr CDN, WebXR for AR,
camera + DeviceOrientation for phones without ARCore.
`core.js` turns triangles / pixels into dots, `shaders.js` draws and morphs them on the GPU, `app.js` is the app.

---

## हिंदी में: GitHub पर कैसे डालें

1. <https://github.com/new> खोलें → नाम `hologram-ar` → **Public** → **Create repository**।
2. **uploading an existing file** पर क्लिक करें।
3. `hologram-ar.zip` को unzip करें, फ़ोल्डर खोलें, **Ctrl + A** से सारी फ़ाइलें चुनें और upload वाले बॉक्स में खींचकर डालें (कोई फ़ोल्डर नहीं है, सब फ़ाइलें बाहर ही हैं) → **Commit changes**।
4. **Settings → Pages** → *Deploy from a branch* → branch **main**, फ़ोल्डर **/ (root)** → **Save**।
5. 1–2 मिनट बाद ऐप यहाँ खुलेगा: `https://आपका-username.github.io/hologram-ar/`। फ़ोन में Chrome से खोलें।

**AR के लिए:** Android फ़ोन, Chrome, और Play Store से "Google Play Services for AR"। iPhone के Safari में AR अभी नहीं चलता, सिर्फ़ viewer चलेगा।

**ARCore नहीं है तो:** ऐप अपने-आप *Camera mode* में चलेगा — फ़ोन का कैमरा + gyroscope। ज़मीन की तरफ़ फ़ोन करके tap करें, होलोग्राम वहीं रुकेगा और फ़ोन घुमाने पर नहीं हिलेगा (बस चलकर पास जाने पर ARCore जितना पक्का नहीं रहता)।

**AR कैसे चलाएँ:** ऐप खोलते ही **Start AR camera** दबाएँ → कैमरा खुलेगा → फ़ोन धीरे घुमाकर ज़मीन ढूँढें → tap करें। होलोग्राम वहीं **lock** हो जाएगा, फ़ोन घुमाने या चलने पर अपनी जगह से नहीं हिलेगा। दूसरी जगह रखना हो तो **📍 Move**, घुमाना हो तो **↻ Turn**, छोटा-बड़ा करना हो तो **− / ＋**।
