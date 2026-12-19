using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEngine;
using UnityEngine.EventSystems;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.UI;
using UnityEngine.Rendering;
using UnityEngine.Rendering.Universal;
using UnityEngine.UIElements;

namespace Fintwin
{
    /// Fintwin, slice 3: a game over the twin's real data. World globe -> country district -> bank lobby -> account money lane
    /// -> packet hops + message envelope -> flag/clear verdict scored against hidden ground truth. Everything is built at runtime.
    public class FintwinGame : MonoBehaviour
    {
        const float R = 5f;
        enum Mode { World, District, Lobby, Lane, Hops }
        static readonly Vector3 DC = new Vector3(2000, 0, 0), LC = new Vector3(4000, 0, 0), LNC = new Vector3(6000, 0, 0);

        // palette
        static readonly Color Ink = new Color(0.92f, 0.95f, 1f), Dim = new Color(0.62f, 0.72f, 0.86f), Orange = new Color(1f, 0.6f, 0.15f);
        static readonly Color Panel = new Color(0.04f, 0.07f, 0.12f, 0.93f), BtnBg = new Color(0.12f, 0.19f, 0.3f), Red = new Color(1f, 0.32f, 0.3f), Green = new Color(0.25f, 0.85f, 0.55f);

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Boot() { if (FindAnyObjectByType<FintwinGame>() == null) new GameObject("FintwinGame").AddComponent<FintwinGame>(); }

        FintwinApi api; Camera cam; Transform globe;
        Mode mode = Mode.World;
        class Hit { public string label; public Action click; public Mode mode; public Transform tr; public bool globe; }
        readonly Dictionary<Collider, Hit> hits = new Dictionary<Collider, Hit>();
        readonly Dictionary<string, Transform> markerByIso = new Dictionary<string, Transform>();
        readonly Dictionary<string, CountryPin> pinIso = new Dictionary<string, CountryPin>();
        readonly List<Transform> hubPins = new List<Transform>(); readonly List<float> hubBase = new List<float>();

        // camera: orbit around `center`
        Vector3 center = Vector3.zero, tCenter = Vector3.zero;
        float yaw = 20, pitch = 15, dist = 16, tYaw = 20, tPitch = 15, tDist = 14, minD = 7.2f, maxD = 30;
        Vector2 pressPos; bool pressing, dragged;
        Vector3 worldView = new Vector3(20, 15, 14); // remembered globe view

        // data
        WorldDto world; LessonsDto lessons; FlowsDto flows; CasesDto cases; int caseIx;
        readonly Dictionary<string, LessonCard[]> cardByKey = new Dictionary<string, LessonCard[]>();
        CountryPin curPin; CountryDto curCountry; BankRow curBank; BankDto curBankDto; AccountRow curAcc; AccountDto curLane; TxnRow curTx; TxnDto curPacket;
        int score, played, right; readonly HashSet<string> done = new HashSet<string>();

        // roots
        GameObject districtRoot, lobbyRoot, laneRoot, hopsRoot, flowRoot;

        // ---------------------------------------------------------------- lifecycle
        void Awake()
        {
            Screen.fullScreenMode = FullScreenMode.Windowed;
            Application.runInBackground = true; // keep simulating and accept input after focus changes (a lost-focus state read as 'stuck')
            try { InputSystem.settings.backgroundBehavior = InputSettings.BackgroundBehavior.IgnoreFocus; } catch (Exception e) { Debug.LogWarning(e.Message); }
            api = gameObject.AddComponent<FintwinApi>();
            var url = Environment.GetEnvironmentVariable("FINTWIN_API"); if (!string.IsNullOrEmpty(url)) api.baseUrl = url;
            if (FindAnyObjectByType<EventSystem>() == null) { var es = new GameObject("EventSystem"); es.AddComponent<EventSystem>(); es.AddComponent<InputSystemUIInputModule>(); }
            BuildScene(); BuildUi(); LoadLessons();
        }

        void Start()
        {
            Status("Loading the world...");
            StartCoroutine(api.Get<WorldDto>("/game/world", w =>
            {
                world = w; foreach (var c in w.countries) pinIso[c.iso2] = c;
                BuildMarkers(); BuildCoastlines();
                StartCoroutine(api.Get<FlowsDto>("/game/flows", f => { flows = f; BuildFlows(); }, e => Debug.LogWarning(e)));
                StartCoroutine(api.Get<CasesDto>("/game/cases", c => cases = c, e => Debug.LogWarning(e)));
                Status(""); Home();
            }, err => Status("ENGINE OFFLINE: " + err)));
        }

        // ---------------------------------------------------------------- scene building
        static Shader Sh(string n) { return Shader.Find(n) ?? Shader.Find("Universal Render Pipeline/Unlit") ?? Shader.Find("Sprites/Default"); }
        static Material Mat(Color c, bool lit = false, float smooth = 0.3f)
        {
            var m = new Material(Sh(lit ? "Universal Render Pipeline/Lit" : "Universal Render Pipeline/Unlit"));
            if (m.HasProperty("_BaseColor")) m.SetColor("_BaseColor", c);
            if (lit && m.HasProperty("_Smoothness")) m.SetFloat("_Smoothness", smooth);
            m.color = c; return m;
        }
        static Color Hdr(Color c, float k) { return new Color(c.r * k, c.g * k, c.b * k, 1f); }
        static Vector3 Dir(float latDeg, float lonDeg)
        {
            float la = latDeg * Mathf.Deg2Rad, lo = lonDeg * Mathf.Deg2Rad;
            return new Vector3(-Mathf.Cos(la) * Mathf.Sin(lo), Mathf.Sin(la), Mathf.Cos(la) * Mathf.Cos(lo));
        }
        GameObject Prim(PrimitiveType t, Transform parent, Vector3 pos, Vector3 scale, Material m, bool collider = false)
        {
            var g = GameObject.CreatePrimitive(t); g.transform.SetParent(parent, false); g.transform.position = pos; g.transform.localScale = scale;
            g.GetComponent<Renderer>().sharedMaterial = m; if (!collider) Destroy(g.GetComponent<Collider>()); return g;
        }

        void BuildScene()
        {
            cam = Camera.main;
            if (cam == null) { var go = new GameObject("Main Camera") { tag = "MainCamera" }; cam = go.AddComponent<Camera>(); go.AddComponent<AudioListener>(); }
            cam.clearFlags = CameraClearFlags.SolidColor; cam.backgroundColor = new Color(0.01f, 0.015f, 0.04f); cam.nearClipPlane = 0.1f; cam.farClipPlane = 400f; cam.allowHDR = true; cam.rect = new Rect(0f, 0f, 0.66f, 1f); // the right third is the HUD panel, so the 3D view centres in the rest
            var sun = FindAnyObjectByType<Light>();
            if (sun == null) { sun = new GameObject("Sun").AddComponent<Light>(); sun.type = LightType.Directional; }
            sun.transform.rotation = Quaternion.Euler(35, -50, 0); sun.intensity = 1.3f; sun.color = new Color(1f, 0.96f, 0.9f); sun.shadows = LightShadows.None;
            RenderSettings.ambientMode = AmbientMode.Flat; RenderSettings.ambientLight = new Color(0.32f, 0.38f, 0.5f);

            var g = GameObject.CreatePrimitive(PrimitiveType.Sphere); g.name = "Globe"; g.transform.localScale = Vector3.one * R * 2f; Destroy(g.GetComponent<Collider>());
            g.GetComponent<Renderer>().sharedMaterial = Mat(new Color(0.07f, 0.16f, 0.3f), true, 0.6f); globe = g.transform;
            var gridMat = Mat(new Color(0.2f, 0.4f, 0.65f));
            for (int lat = -60; lat <= 60; lat += 30) GridLine("lat" + lat, 96, i => Dir(lat, i * 360f / 96f), gridMat);
            for (int lon = 0; lon < 360; lon += 30) GridLine("lon" + lon, 64, i => Dir(-90f + i * 180f / 64f, lon), gridMat);
            // thin atmosphere shell
            var atm = Prim(PrimitiveType.Sphere, transform, Vector3.zero, Vector3.one * R * 2.08f, Mat(new Color(0.15f, 0.35f, 0.8f, 0.05f)));
            atm.name = "Atmosphere"; atm.SetActive(false);
            SetupPost();
        }

        void GridLine(string n, int segs, Func<int, Vector3> pt, Material m)
        {
            var o = new GameObject(n); o.transform.SetParent(globe, false);
            var lr = o.AddComponent<LineRenderer>(); lr.useWorldSpace = false; lr.sharedMaterial = m; lr.positionCount = segs + 1;
            lr.startColor = lr.endColor = new Color(0.2f, 0.4f, 0.65f); lr.widthMultiplier = 0.0015f;
            for (int i = 0; i <= segs; i++) lr.SetPosition(i, pt(i) * 0.501f);
        }

        void SetupPost()
        {
            try
            {
                var vgo = new GameObject("PostFX"); var vol = vgo.AddComponent<Volume>(); vol.isGlobal = true;
                var prof = ScriptableObject.CreateInstance<VolumeProfile>(); var bl = prof.Add<Bloom>(true);
                bl.threshold.Override(0.9f); bl.intensity.Override(0.8f); bl.scatter.Override(0.6f);
                vol.profile = prof; cam.GetUniversalAdditionalCameraData().renderPostProcessing = true;
            }
            catch (Exception e) { Debug.LogWarning("post FX skipped: " + e.Message); }
        }

        Material hubMat, normalMat, emptyMat;
        void BuildMarkers()
        {
            hubMat = Mat(Hdr(Orange, 2.2f)); normalMat = Mat(Hdr(new Color(0.3f, 0.9f, 1f), 1.6f)); emptyMat = Mat(new Color(0.4f, 0.45f, 0.55f));
            var pins = new GameObject("Pins").transform;
            foreach (var c in world.countries)
            {
                var m = GameObject.CreatePrimitive(PrimitiveType.Sphere); m.name = "pin_" + c.iso2; m.transform.SetParent(pins, true);
                m.transform.position = Dir(c.lat, c.lon) * R;
                float s = 0.06f + 0.035f * Mathf.Sqrt(c.accounts) + (c.hub ? 0.04f : 0f); s = Mathf.Min(s, 0.3f);
                m.transform.localScale = Vector3.one * s;
                m.GetComponent<Renderer>().sharedMaterial = c.hub ? hubMat : (c.accounts > 0 ? normalMat : emptyMat);
                var col = m.GetComponent<Collider>(); ((SphereCollider)col).radius = 0.5f * Mathf.Max(1f, 0.26f / s);
                var pin = c;
                hits[col] = new Hit { label = $"{pin.name}  -  {pin.banks} banks", mode = Mode.World, tr = m.transform, globe = true, click = () => OpenCountry(pin) };
                markerByIso[c.iso2] = m.transform;
                if (c.hub) { hubPins.Add(m.transform); hubBase.Add(s); if (c.accounts > 0) AddTag(m.transform, c.iso2, Mode.World, 24, Orange, true, 15f); }
            }
        }

        void BuildCoastlines()
        {
            CoastDto cd;
            try { cd = JsonUtility.FromJson<CoastDto>(File.ReadAllText(Path.Combine(Application.streamingAssetsPath, "coastlines.json"))); }
            catch (Exception e) { Debug.LogError("coastlines.json not loaded: " + e.Message); return; }
            var rt = new GameObject("Coastlines").transform; var mat = Mat(Hdr(new Color(0.35f, 0.78f, 0.62f), 1.3f));
            foreach (var line in cd.lines)
            {
                int n = line.p.Length / 2; if (n < 2) continue;
                var go = new GameObject("coast"); go.transform.SetParent(rt, false);
                var lr = go.AddComponent<LineRenderer>(); lr.useWorldSpace = true; lr.sharedMaterial = mat; lr.widthMultiplier = 0.028f; lr.positionCount = n; lr.numCornerVertices = 2;
                lr.startColor = lr.endColor = new Color(0.35f, 0.78f, 0.62f); lr.shadowCastingMode = ShadowCastingMode.Off;
                var pts = new Vector3[n]; for (int i = 0; i < n; i++) pts[i] = Dir(line.p[2 * i + 1], line.p[2 * i]) * (R * 1.004f);
                lr.SetPositions(pts);
            }
        }

        // live payment flows between countries: real cross-border counts from the twin, drawn as arcs with travelling comets
        class Comet { public Transform tr; public Vector3[] pts; public float t, speed; }
        readonly List<Comet> comets = new List<Comet>();
        static Vector3[] ArcPts(Vector3 a, Vector3 b, int n, float lift)
        {
            var pts = new Vector3[n + 1]; float ang = Vector3.Angle(a, b);
            for (int k = 0; k <= n; k++) { float t = k / (float)n; pts[k] = Vector3.Slerp(a, b, t).normalized * R * (1.01f + lift * Mathf.Sin(Mathf.PI * t) * ang / 180f); }
            return pts;
        }
        Comet MakeComet(Transform parent, Vector3[] pts, Color c, float width, float speed)
        {
            var go = Prim(PrimitiveType.Sphere, parent, pts[0], Vector3.one * width * 2.2f, Mat(Hdr(c, 3f)));
            var tr = go.AddComponent<TrailRenderer>(); tr.time = 0.7f; tr.widthMultiplier = width * 1.4f; tr.sharedMaterial = Mat(Hdr(c, 2f)); tr.startColor = Hdr(c, 2f); tr.endColor = new Color(c.r, c.g, c.b, 0f);
            return new Comet { tr = go.transform, pts = pts, t = UnityEngine.Random.value, speed = speed };
        }
        void BuildFlows()
        {
            if (flowRoot != null) Destroy(flowRoot); flowRoot = new GameObject("Flows"); var mat = Mat(Hdr(new Color(0.3f, 0.85f, 1f), 1.2f));
            int made = 0;
            foreach (var f in flows.flows)
            {
                if (made >= 36) break;
                if (!markerByIso.TryGetValue(f.src, out var a) || !markerByIso.TryGetValue(f.dst, out var b)) continue;
                var pts = ArcPts(a.position.normalized, b.position.normalized, 36, 0.45f);
                var lr = new GameObject("flow").AddComponent<LineRenderer>(); lr.transform.SetParent(flowRoot.transform, false); lr.useWorldSpace = true; lr.sharedMaterial = mat;
                lr.widthMultiplier = 0.012f + 0.002f * Mathf.Min(f.n, 8); lr.positionCount = pts.Length; lr.SetPositions(pts); lr.startColor = lr.endColor = new Color(0.3f, 0.85f, 1f, 0.5f);
                comets.Add(MakeComet(flowRoot.transform, pts, new Color(1f, 0.8f, 0.3f), 0.05f, 0.18f + 0.05f * (made % 4)));
                made++;
            }
        }

        // ---------------------------------------------------------------- view / camera
        void SetView(Mode m, Vector3 c, float yw, float pt, float d, float mn, float mx)
        {
            mode = m; tCenter = c; tYaw = yw; tPitch = pt; tDist = d; minD = mn; maxD = mx;
            center = c; yaw = yw + 22f; pitch = pt; dist = d * 1.7f; // fly-in: start wide and settle
            if (flowRoot != null) flowRoot.SetActive(m == Mode.World);
        }

        void CamStep()
        {
            float k = 1f - Mathf.Exp(-5.5f * Time.deltaTime);
            center = Vector3.Lerp(center, tCenter, k); yaw = Mathf.LerpAngle(yaw, tYaw, k); pitch = Mathf.Lerp(pitch, tPitch, k); dist = Mathf.Lerp(dist, tDist, k);
            cam.transform.position = center + Dir(pitch, yaw) * dist;
            if (Time.unscaledTime < shakeUntil) cam.transform.position += UnityEngine.Random.insideUnitSphere * shakeAmp;
            cam.transform.rotation = Quaternion.LookRotation((center - cam.transform.position).normalized, Vector3.up);
        }

        // ---------------------------------------------------------------- UI plumbing
        VisualElement root, bar, panelBox, footer, capCard, narrBox, cursor, tagLayer, tipBox;
        Label titleL, scoreL, tipL, narrL, questL, statusL, capL, capTag;
        ScrollView list; Button backBtn, homeBtn, autoBtn, fullBtn;
        UIDocument doc;
        const int FS = 30, FSM = 26, FSL = 40;

        static Label L(string t, int size = FS, Color? c = null, bool bold = false)
        {
            var l = new Label(t); l.style.fontSize = size; l.style.color = c ?? Ink; l.style.whiteSpace = WhiteSpace.Normal; l.style.flexShrink = 0;
            if (bold) l.style.unityFontStyleAndWeight = FontStyle.Bold; return l;
        }
        static Button B(string t, Action a, Color? bg = null, Color? fg = null, int size = FS)
        {
            var b = new Button(a) { text = t };
            b.style.unityTextAlign = TextAnchor.MiddleCenter; b.style.whiteSpace = WhiteSpace.Normal; b.style.flexShrink = 0; b.style.fontSize = size;
            b.style.paddingTop = 12; b.style.paddingBottom = 12; b.style.paddingLeft = 18; b.style.paddingRight = 18; b.style.marginBottom = 8; b.style.marginLeft = 4; b.style.marginRight = 4;
            b.style.backgroundColor = bg ?? BtnBg; b.style.color = fg ?? Ink; b.style.unityFontStyleAndWeight = FontStyle.Bold;
            b.style.borderTopWidth = b.style.borderBottomWidth = b.style.borderLeftWidth = b.style.borderRightWidth = 0;
            b.style.borderTopLeftRadius = b.style.borderTopRightRadius = b.style.borderBottomLeftRadius = b.style.borderBottomRightRadius = 12; return b;
        }
        /// Icon square (one glyph) + big value, as in a game inventory row.
        static VisualElement Row(string glyph, string text, Color ic, int size = FS, Color? tc = null)
        {
            var r = new VisualElement(); r.style.flexDirection = FlexDirection.Row; r.style.alignItems = Align.Center; r.style.marginBottom = 8; r.style.flexShrink = 0;
            var i = new Label(glyph); i.style.width = 56; i.style.height = 56; i.style.unityTextAlign = TextAnchor.MiddleCenter; i.style.fontSize = 32; i.style.color = Color.black;
            i.style.unityFontStyleAndWeight = FontStyle.Bold; i.style.backgroundColor = ic; i.style.marginRight = 14; i.style.flexShrink = 0;
            i.style.borderTopLeftRadius = i.style.borderTopRightRadius = i.style.borderBottomLeftRadius = i.style.borderBottomRightRadius = 12;
            var t = L(text, size, tc); t.style.flexShrink = 1; r.Add(i); r.Add(t); return r;
        }
        static Label Chip(string t, Color bg, Color? fg = null)
        {
            var l = L(t, FSM, fg ?? Color.black, true); l.style.backgroundColor = bg; l.style.paddingLeft = 14; l.style.paddingRight = 14; l.style.paddingTop = 6; l.style.paddingBottom = 6;
            l.style.marginRight = 8; l.style.marginBottom = 8; l.style.borderTopLeftRadius = l.style.borderTopRightRadius = l.style.borderBottomLeftRadius = l.style.borderBottomRightRadius = 16; return l;
        }
        static VisualElement ChipRow() { var v = new VisualElement(); v.style.flexDirection = FlexDirection.Row; v.style.flexWrap = Wrap.Wrap; v.style.flexShrink = 0; v.style.marginBottom = 6; return v; }

        void BuildUi()
        {
            var ps = ScriptableObject.CreateInstance<PanelSettings>();
            ps.scaleMode = PanelScaleMode.ScaleWithScreenSize; ps.referenceResolution = new Vector2Int(1920, 1080); ps.screenMatchMode = PanelScreenMatchMode.MatchWidthOrHeight; ps.match = 0.5f;
            ps.themeStyleSheet = ScriptableObject.CreateInstance<ThemeStyleSheet>();
            var go = new GameObject("UI"); go.transform.SetParent(transform); doc = go.AddComponent<UIDocument>(); doc.panelSettings = ps;
            root = doc.rootVisualElement; Abs(root, 0, 0, 0, 0); root.pickingMode = PickingMode.Ignore;

            tagLayer = new VisualElement(); Abs(tagLayer, 0, 0, 0, 0); tagLayer.pickingMode = PickingMode.Ignore; root.Add(tagLayer);

            bar = new VisualElement(); Abs(bar, 0, 0, 0, null); bar.style.height = 96; bar.style.flexDirection = FlexDirection.Row; bar.style.alignItems = Align.Center; bar.style.paddingLeft = 16; bar.style.paddingRight = 16;
            bar.style.backgroundColor = new Color(0.03f, 0.05f, 0.09f, 0.94f); root.Add(bar);
            backBtn = B("< BACK", Back, new Color(0.2f, 0.34f, 0.55f)); homeBtn = B("HOME", Home, new Color(0.14f, 0.22f, 0.36f));
            bar.Add(backBtn); bar.Add(homeBtn);
            titleL = L("FINTWIN", FSL - 6, Orange, true); titleL.style.marginLeft = 16; titleL.style.flexGrow = 1; titleL.style.whiteSpace = WhiteSpace.NoWrap; titleL.style.flexShrink = 1; titleL.style.minWidth = 0; titleL.style.overflow = Overflow.Hidden; titleL.style.textOverflow = TextOverflow.Ellipsis; bar.Add(titleL);
            scoreL = L("", FS, Green, true); scoreL.style.marginRight = 16; bar.Add(scoreL);
            autoBtn = B("AUTO [A]", ToggleAuto, new Color(0.35f, 0.2f, 0.55f)); fullBtn = B("FULL [F]", ToggleFull, new Color(0.14f, 0.22f, 0.36f));
            var gl = B("? LEARN", ShowGlossary, new Color(0.08f, 0.3f, 0.24f));
            bar.Add(autoBtn); bar.Add(fullBtn); bar.Add(gl);

            panelBox = new VisualElement(); Abs(panelBox, null, 100, 0, 0); panelBox.style.width = 660; panelBox.style.backgroundColor = Panel; panelBox.style.paddingLeft = 22; panelBox.style.paddingRight = 22; panelBox.style.paddingTop = 14;
            panelBox.style.borderTopLeftRadius = panelBox.style.borderBottomLeftRadius = 20; root.Add(panelBox);
            list = new ScrollView(ScrollViewMode.Vertical); list.style.flexGrow = 1; panelBox.Add(list);
            footer = new VisualElement(); footer.style.flexShrink = 0; footer.style.flexDirection = FlexDirection.Row; footer.style.paddingTop = 8; footer.style.paddingBottom = 10; panelBox.Add(footer);

            questL = L("", FS, Color.black, true); questL.style.backgroundColor = Orange; questL.style.paddingLeft = 18; questL.style.paddingRight = 18; questL.style.paddingTop = 8; questL.style.paddingBottom = 8;
            questL.style.borderTopLeftRadius = questL.style.borderTopRightRadius = questL.style.borderBottomLeftRadius = questL.style.borderBottomRightRadius = 20;
            Abs(questL, 24, 108, null, null); questL.pickingMode = PickingMode.Ignore; root.Add(questL);

            capCard = new VisualElement(); Abs(capCard, 24, null, null, 24); capCard.style.width = 960; capCard.style.backgroundColor = new Color(0.04f, 0.1f, 0.09f, 0.94f); capCard.style.borderLeftWidth = 8; capCard.style.borderLeftColor = Green;
            capCard.style.paddingLeft = 18; capCard.style.paddingRight = 18; capCard.style.paddingTop = 10; capCard.style.paddingBottom = 10; capCard.style.display = DisplayStyle.None; root.Add(capCard);
            capL = L("", FS, Ink); capCard.Add(capL); capTag = L("", FSM - 2, Green, true); capTag.style.marginTop = 4; capCard.Add(capTag);

            narrBox = new VisualElement(); Abs(narrBox, null, null, null, 150); narrBox.style.alignSelf = Align.Center; narrBox.style.left = 560; narrBox.style.backgroundColor = new Color(0.25f, 0.12f, 0.45f, 0.95f);
            narrBox.style.paddingLeft = 28; narrBox.style.paddingRight = 28; narrBox.style.paddingTop = 12; narrBox.style.paddingBottom = 12; narrBox.pickingMode = PickingMode.Ignore; narrBox.style.display = DisplayStyle.None;
            narrBox.style.borderTopLeftRadius = narrBox.style.borderTopRightRadius = narrBox.style.borderBottomLeftRadius = narrBox.style.borderBottomRightRadius = 24;
            narrL = L("", FSL, Color.white, true); narrL.pickingMode = PickingMode.Ignore; narrBox.Add(narrL); root.Add(narrBox);

            statusL = L("", FSM, Dim); Abs(statusL, 24, null, null, 6); statusL.pickingMode = PickingMode.Ignore; root.Add(statusL);

            tipBox = new VisualElement(); tipBox.style.position = Position.Absolute; tipBox.style.backgroundColor = new Color(0, 0, 0, 0.85f); tipBox.style.paddingLeft = 14; tipBox.style.paddingRight = 14; tipBox.style.paddingTop = 6; tipBox.style.paddingBottom = 6;
            tipBox.pickingMode = PickingMode.Ignore; tipBox.style.display = DisplayStyle.None; tipL = L("", FSM); tipL.pickingMode = PickingMode.Ignore; tipBox.Add(tipL); root.Add(tipBox);

            cursor = new VisualElement(); cursor.style.position = Position.Absolute; cursor.style.width = 44; cursor.style.height = 44; cursor.style.borderTopWidth = cursor.style.borderBottomWidth = cursor.style.borderLeftWidth = cursor.style.borderRightWidth = 6;
            cursor.style.borderTopColor = cursor.style.borderBottomColor = cursor.style.borderLeftColor = cursor.style.borderRightColor = new Color(1f, 0.35f, 0.9f);
            cursor.style.borderTopLeftRadius = cursor.style.borderTopRightRadius = cursor.style.borderBottomLeftRadius = cursor.style.borderBottomRightRadius = 22; cursor.style.display = DisplayStyle.None; cursor.pickingMode = PickingMode.Ignore; root.Add(cursor);
            RefreshHud();
        }

        static void Abs(VisualElement e, float? l, float? t, float? r, float? b)
        {
            e.style.position = Position.Absolute; if (l != null) e.style.left = l.Value; if (t != null) e.style.top = t.Value; if (r != null) e.style.right = r.Value; if (b != null) e.style.bottom = b.Value;
        }

        void Status(string s) { if (statusL != null) statusL.text = s; }
        void RefreshHud()
        {
            scoreL.text = played == 0 ? "" : $"SCORE {score}   {right}/{played}";
            autoBtn.text = autoOn ? (paused ? "RESUME [SPACE]" : "STOP [A]") : "AUTO [A]";
            titleL.text = stack.Count == 0 ? "FINTWIN" : string.Join(" > ", stack.Select(n => n.name).Skip(Math.Max(0, stack.Count - 2)));
            backBtn.SetEnabled(stack.Count > 1);
        }

        void Quest(string s) { questL.text = s; questL.style.display = string.IsNullOrEmpty(s) ? DisplayStyle.None : DisplayStyle.Flex; }

        Vector2 P(Vector3 w) { return RuntimePanelUtils.CameraTransformWorldToPanel(root.panel, w, cam); }
        bool OverUi(Vector2 mp)
        {
            if (root == null || root.panel == null) return false;
            var pp = RuntimePanelUtils.ScreenToPanel(root.panel, new Vector2(mp.x, Screen.height - mp.y));
            var e = root.panel.Pick(pp); return e != null && e != root.panel.visualTree && e != root && e != tagLayer;
        }

        // ---------------------------------------------------------------- billboard tags (3D labels)
        class Tag { public Transform tr; public Label lab; public Mode mode; public bool globe; public float maxDist; }
        readonly List<Tag> tags = new List<Tag>();
        Tag AddTag(Transform tr, string text, Mode m, int size, Color c, bool globeSide = false, float maxDist = 999f)
        {
            var l = L(text, size, c, true); l.style.position = Position.Absolute; l.pickingMode = PickingMode.Ignore; l.style.whiteSpace = WhiteSpace.NoWrap;
            l.style.backgroundColor = new Color(0, 0, 0, 0.55f); l.style.paddingLeft = 8; l.style.paddingRight = 8; l.style.borderTopLeftRadius = l.style.borderTopRightRadius = l.style.borderBottomLeftRadius = l.style.borderBottomRightRadius = 8;
            tagLayer.Add(l); var t = new Tag { tr = tr, lab = l, mode = m, globe = globeSide, maxDist = maxDist }; tags.Add(t); return t;
        }
        void UpdateTags()
        {
            var used = new List<Rect>();
            for (int i = tags.Count - 1; i >= 0; i--)
            {
                var t = tags[i];
                if (t.tr == null) { t.lab.RemoveFromHierarchy(); tags.RemoveAt(i); continue; }
                bool vis = t.mode == mode || (t.mode == Mode.World && mode == Mode.Hops && t.globe && false);
                Vector3 w = t.tr.position + (t.globe ? t.tr.position.normalized * 0.25f : Vector3.up * 0.2f);
                if (vis && t.globe) vis = Vector3.Dot(t.tr.position.normalized, cam.transform.position.normalized) > 0.25f && dist < t.maxDist;
                if (vis) vis = Vector3.Dot(cam.transform.forward, w - cam.transform.position) > 0;
                t.lab.style.display = vis ? DisplayStyle.Flex : DisplayStyle.None;
                if (vis)
                {
                    var p = P(w); float x = p.x - 30, y = p.y - 44, tw = Mathf.Max(60, t.lab.text.Length * 17f), th = 44f;
                    for (int k = 0; k < 4; k++) { var r = new Rect(x, y, tw, th); bool hit = false; foreach (var u in used) if (u.Overlaps(r)) { hit = true; y = u.yMax + 2; break; } if (!hit) break; }
                    used.Add(new Rect(x, y, tw, th)); t.lab.style.left = x; t.lab.style.top = y;
                }
            }
        }
        void DropScene(ref GameObject go, Mode m)
        {
            if (go != null) Destroy(go); go = new GameObject(m + "Root");
            foreach (var k in hits.Where(kv => kv.Key == null || kv.Value.mode == m && kv.Value.tr == null).Select(kv => kv.Key).ToList()) hits.Remove(k);
            citizens.RemoveAll(c => c.tr == null); coins.RemoveAll(c => c.tr == null);
        }
        void Reg(GameObject g, string label, Mode m, Action click) { hits[g.GetComponent<Collider>()] = new Hit { label = label, mode = m, tr = g.transform, click = click }; }

        // ---------------------------------------------------------------- navigation (one code path for mouse, keys, buttons and the agent)
        class Nav { public string name; public Action enter; }
        readonly List<Nav> stack = new List<Nav>();
        void Go(string name, Action enter) { stack.Add(new Nav { name = name, enter = enter }); Debug.Log("FINTWIN_NAV " + name); verdictDone = false; enter(); RefreshHud(); }
        void Back()
        {
            if (stack.Count <= 1) return;
            Debug.Log("FINTWIN_INPUT back");
            stack.RemoveAt(stack.Count - 1); var n = stack[stack.Count - 1]; stack.RemoveAt(stack.Count - 1); Go(n.name, n.enter);
        }
        void Home() { Debug.Log("FINTWIN_INPUT home"); stack.Clear(); Go("WORLD", EnterWorld); }
        Action Once(Action<Action> body, Action then) { Action t = then; return () => { var x = t; t = null; body(x); }; }

        void Header(string kicker, string title)
        {
            list.Clear(); footer.Clear(); tipBox.style.display = DisplayStyle.None;
            var k = L(kicker, FSM, Orange, true); list.Add(k); var t = L(title, FSL, Color.white, true); t.style.marginBottom = 10; list.Add(t);
        }
        void Err(string e) { list.Clear(); list.Add(L("ENGINE ERROR", FSL, Red, true)); list.Add(L(e, FSM, Dim)); }

        // ---------------------------------------------------------------- level: WORLD
        void EnterWorld()
        {
            ClearHopsAndScenes();
            SetView(Mode.World, Vector3.zero, worldView.x, worldView.y, worldView.z, 7.2f, 30f);
            Header("LEVEL 1", "THE WORLD");
            if (world == null) { list.Add(L("Loading...", FS)); return; }
            int hubs = world.countries.Count(c => c.hub), withAcc = world.countries.Count(c => c.accounts > 0);
            var w = ChipRow(); w.Add(Chip(world.countries.Length + " COUNTRIES", new Color(0.5f, 0.8f, 1f))); w.Add(Chip(hubs + " HUBS", Orange)); w.Add(Chip(withAcc + " ACTIVE", Green)); list.Add(w);
            list.Add(Row(">", "Money arcs = real payment flows", new Color(0.3f, 0.85f, 1f)));
            list.Add(Row("o", "Click a glowing country", Orange));
            footer.Add(B("PLAY MISSION", () => StartMission(null), new Color(0.78f, 0.35f, 0.08f), Color.white, FS + 4));
            Quest("QUEST: PICK A COUNTRY");
            Caption("level:world");
        }

        void ClearHopsAndScenes() { if (hopsRoot != null) { Destroy(hopsRoot); hopsRoot = null; } packetPath = null; }

        void StartMission(Action then)
        {
            if (cases == null || cases.cases == null || cases.cases.Length == 0) { Status("No cases loaded."); return; }
            var cs = cases.cases[caseIx++ % cases.cases.Length]; MissionTo(cs, then);
        }
        void MissionTo(CaseRow cs, Action then)
        {
            if (!pinIso.TryGetValue(cs.country, out var pin)) { Status("Case country missing"); return; }
            Debug.Log("FINTWIN_MISSION " + cs.account_id);
            stack.Clear(); stack.Add(new Nav { name = "WORLD", enter = EnterWorld });
            OpenCountry(pin, () =>
            {
                var bank = curCountry.banks.FirstOrDefault(b => b.bank_id == cs.bank_id); if (bank == null) return;
                OpenBank(bank, () =>
                {
                    var acc = curBankDto.accounts.FirstOrDefault(a => a.account_id == cs.account_id) ?? curBankDto.accounts.FirstOrDefault(); if (acc == null) return;
                    OpenLane(acc, then);
                });
            });
        }

        // ---------------------------------------------------------------- level: COUNTRY (3D district)
        void OpenCountry(CountryPin pin, Action then = null) { Debug.Log("FINTWIN_INPUT pick " + pin.iso2); worldView = new Vector3(pin.lon, Mathf.Clamp(pin.lat, -70, 70), 11f); Go(pin.name, Once(t => EnterCountry(pin, t), then)); }

        void EnterCountry(CountryPin pin, Action then)
        {
            curPin = pin; Header("LEVEL 2 - " + pin.iso2, pin.name.ToUpper()); list.Add(L("Building the district...", FSM, Dim));
            // fly the globe toward the country first so the zoom feels continuous
            tYaw = pin.lon; tPitch = Mathf.Clamp(pin.lat, -70, 70); tDist = 8.5f;
            StartCoroutine(api.Get<CountryDto>("/game/country/" + pin.iso2, d =>
            {
                curCountry = d; BuildDistrict(d, pin);
                SetView(Mode.District, DC, 28f, 38f, 52f, 22f, 95f);
                Header("LEVEL 2 - " + pin.iso2, pin.name.ToUpper()); var c = d.country;
                var w = ChipRow(); w.Add(Chip("TIER " + c.tier, c.tier == "C" ? Red : (c.tier == "B" ? Orange : Green)));
                if (c.hub == "1" || c.hub == "True" || c.hub == "true") w.Add(Chip("HUB", Orange));
                w.Add(Chip(c.income_group.ToUpper(), new Color(0.6f, 0.8f, 1f))); list.Add(w);
                list.Add(Row("$", "GDP/head " + Num(c.gdp_pc), new Color(0.5f, 0.9f, 0.6f)));
                list.Add(Row("%", "Banked " + F(c.findex, "0") + "%", new Color(0.4f, 0.8f, 1f)));
                list.Add(Row("!", "Sanctions: " + c.sanction_entries, Red));
                foreach (var b in d.banks.OrderByDescending(x => x.accounts).Take(6)) { var bb = b; list.Add(B(bb.bic + "   " + bb.accounts + " accts", () => OpenBank(bb), null, null, FS)); }
                if (d.banks.Length == 0) list.Add(L("No banks here yet.", FS, Dim));
                Quest("QUEST: ENTER A BANK"); Caption("level:country"); then?.Invoke();
            }, Err));
        }

        class Citizen { public Transform tr; public Vector3 target; public float speed; public Vector3 c; public float r; }
        readonly List<Citizen> citizens = new List<Citizen>();
        readonly Dictionary<string, Transform> buildingByBank = new Dictionary<string, Transform>();

        void BuildDistrict(CountryDto d, CountryPin pin)
        {
            DropScene(ref districtRoot, Mode.District); buildingByBank.Clear(); var rt = districtRoot.transform;
            Prim(PrimitiveType.Cube, rt, DC + new Vector3(0, -0.25f, 0), new Vector3(90, 0.5f, 90), Mat(new Color(0.09f, 0.12f, 0.17f), true, 0.1f));
            var road = Mat(new Color(0.16f, 0.19f, 0.26f), true, 0.1f);
            Prim(PrimitiveType.Cube, rt, DC + new Vector3(0, 0.03f, 0), new Vector3(90, 0.05f, 4), road); Prim(PrimitiveType.Cube, rt, DC + new Vector3(0, 0.03f, 0), new Vector3(4, 0.05f, 90), road);
            // SWIFT / rail hub tower at the centre
            var tower = Mat(Hdr(Orange, 1.4f));
            var hub = Prim(PrimitiveType.Cylinder, rt, DC + new Vector3(0, 7, 0), new Vector3(2.4f, 7, 2.4f), Mat(new Color(0.85f, 0.45f, 0.1f), true, 0.5f), true);
            Prim(PrimitiveType.Sphere, rt, DC + new Vector3(0, 14.6f, 0), Vector3.one * 2.6f, tower); AddTag(hub.transform, "RAIL HUB", Mode.District, 30, Orange).tr = hub.transform;
            hubSpin = Prim(PrimitiveType.Cube, rt, DC + new Vector3(0, 11f, 0), new Vector3(5.5f, 0.3f, 0.3f), tower).transform;
            Reg(hub, "Payment rail hub", Mode.District, () => Status("The hub where SWIFT, SEPA and card rails meet."));
            // regulator building with columns
            var white = Mat(new Color(0.85f, 0.88f, 0.95f), true, 0.4f); var rp = DC + new Vector3(-24, 0, -22);
            var reg = Prim(PrimitiveType.Cube, rt, rp + new Vector3(0, 2.2f, 0), new Vector3(11, 4.4f, 6), white, true);
            Prim(PrimitiveType.Cube, rt, rp + new Vector3(0, 4.7f, 0), new Vector3(12.4f, 0.8f, 7.4f), white);
            for (int i = 0; i < 5; i++) Prim(PrimitiveType.Cylinder, rt, rp + new Vector3(-4.5f + i * 2.25f, 2.1f, 3.6f), new Vector3(0.7f, 2.1f, 0.7f), white);
            AddTag(reg.transform, "REGULATOR", Mode.District, 30, new Color(0.7f, 0.85f, 1f)); Reg(reg, "Regulator: sets the rules banks must follow", Mode.District, () => Caption("level:country"));
            // banks on a ring: height by accounts, colour by message standard, BIC sign
            var banks = d.banks.OrderByDescending(b => b.accounts).Take(12).ToArray();
            for (int i = 0; i < banks.Length; i++)
            {
                var b = banks[i]; float a = (i / (float)Math.Max(banks.Length, 1)) * 360f * Mathf.Deg2Rad + 0.4f; float rr = i % 2 == 0 ? 19f : 27f;
                var pos = DC + new Vector3(Mathf.Cos(a) * rr, 0, Mathf.Sin(a) * rr); float h = Mathf.Clamp(3f + Mathf.Sqrt(Mathf.Max(b.accounts, 1)) * 1.1f, 3f, 16f);
                bool native = b.iso20022_native == "1";
                var body = Prim(PrimitiveType.Cube, rt, pos + new Vector3(0, h / 2, 0), new Vector3(5.5f, h, 5.5f), Mat(native ? new Color(0.2f, 0.45f, 0.55f) : new Color(0.45f, 0.4f, 0.32f), true, 0.7f), true);
                var win = Mat(Hdr(native ? new Color(0.5f, 1f, 1f) : new Color(1f, 0.8f, 0.45f), 1.5f));
                for (float y = 1.2f; y < h - 0.4f; y += 1.5f) Prim(PrimitiveType.Cube, rt, pos + new Vector3(0, y, 0), new Vector3(5.62f, 0.22f, 5.62f), win);
                Prim(PrimitiveType.Cube, rt, pos + new Vector3(0, h + 0.3f, 0), new Vector3(6.2f, 0.6f, 6.2f), Mat(new Color(0.1f, 0.12f, 0.16f), true));
                var bank = b; buildingByBank[b.bank_id] = body.transform;
                AddTag(body.transform, b.bic, Mode.District, 28, Color.white).tr = body.transform;
                Reg(body, $"{b.bic}  -  {b.accounts} accounts", Mode.District, () => OpenBank(bank));
            }
            // citizens walking between random points
            for (int i = 0; i < 28; i++)
            {
                var cz = Prim(PrimitiveType.Capsule, rt, DC + new Vector3(UnityEngine.Random.Range(-35f, 35f), 0.6f, UnityEngine.Random.Range(-35f, 35f)), new Vector3(0.45f, 0.6f, 0.45f), Mat(Color.HSVToRGB(UnityEngine.Random.value, 0.5f, 1f), false));
                citizens.Add(new Citizen { tr = cz.transform, c = DC, r = 38f, speed = UnityEngine.Random.Range(1.2f, 2.4f), target = DC + new Vector3(UnityEngine.Random.Range(-35f, 35f), 0.6f, UnityEngine.Random.Range(-35f, 35f)) });
            }
        }
        Transform hubSpin;

        // ---------------------------------------------------------------- level: BANK (lobby)
        void OpenBank(BankRow b, Action then = null) { Debug.Log("FINTWIN_INPUT bank " + b.bic); Go(b.bic, Once(t => EnterBank(b, t), then)); }

        void EnterBank(BankRow b, Action then)
        {
            curBank = b; Header("LEVEL 3 - BANK", b.bic); list.Add(L("Opening the lobby...", FSM, Dim));
            StartCoroutine(api.Get<BankDto>("/game/bank/" + b.bank_id, d =>
            {
                curBankDto = d; BuildLobby(b, d);
                SetView(Mode.Lobby, LC + new Vector3(0, 1.2f, -3f), 0f, 18f, 13f, 6f, 40f);
                Header("LEVEL 3 - BANK", b.bic);
                var w = ChipRow(); w.Add(Chip(b.iso20022_native == "1" ? "ISO 20022" : "SWIFT MT", b.iso20022_native == "1" ? Green : Orange));
                w.Add(Chip("SCREEN " + F(b.screening_quality, "0.00"), new Color(0.6f, 0.8f, 1f))); list.Add(w);
                foreach (var a in d.accounts.Take(8)) { var aa = a; list.Add(B(Short(aa.account_id) + "   " + aa.segment, () => OpenLane(aa), null, null, FS)); }
                Quest("QUEST: OPEN A TERMINAL"); Caption("level:bank"); then?.Invoke();
            }, Err));
        }

        void BuildLobby(BankRow b, BankDto d)
        {
            DropScene(ref lobbyRoot, Mode.Lobby); var rt = lobbyRoot.transform;
            Prim(PrimitiveType.Cube, rt, LC + new Vector3(0, -0.15f, 0), new Vector3(36, 0.3f, 24), Mat(new Color(0.55f, 0.58f, 0.62f), true, 0.8f));
            var wall = Prim(PrimitiveType.Cube, rt, LC + new Vector3(0, 5, -9), new Vector3(36, 10, 0.5f), Mat(new Color(0.16f, 0.22f, 0.32f), true));
            var sign = Prim(PrimitiveType.Cube, rt, LC + new Vector3(0, 7.2f, -8.6f), new Vector3(10, 1.6f, 0.2f), Mat(Hdr(Orange, 1.6f)));
            Prim(PrimitiveType.Cube, rt, LC + new Vector3(0, 0.6f, -5.2f), new Vector3(30, 1.2f, 1.2f), Mat(new Color(0.3f, 0.2f, 0.12f), true, 0.6f)); // counter
            var shown = d.accounts.Take(8).ToArray();
            for (int i = 0; i < shown.Length; i++)
            {
                float x = (i - (shown.Length - 1) / 2f) * 3.6f; var a = shown[i];
                var term = Prim(PrimitiveType.Cube, rt, LC + new Vector3(x, 1.1f, -3.4f), new Vector3(2.2f, 1.5f, 1.2f), Mat(new Color(0.1f, 0.12f, 0.18f), true), true);
                Prim(PrimitiveType.Cube, rt, LC + new Vector3(x, 1.5f, -2.78f), new Vector3(1.8f, 0.9f, 0.05f), Mat(Hdr(new Color(0.3f, 1f, 0.6f), 1.6f)));
                var teller = Prim(PrimitiveType.Capsule, rt, LC + new Vector3(x, 1.4f, -4.5f), new Vector3(0.8f, 1.1f, 0.8f), Mat(new Color(0.9f, 0.8f, 0.6f)));
                AddTag(term.transform, "..." + a.account_id.Substring(Math.Max(0, a.account_id.Length - 4)), Mode.Lobby, 26, Color.white);
                Reg(term, "Account " + Short(a.account_id) + " - " + a.segment, Mode.Lobby, () => OpenLane(a));
                terminalByAcc[a.account_id] = term.transform;
            }
            for (int i = 0; i < 8; i++)
            {
                var cz = Prim(PrimitiveType.Capsule, rt, LC + new Vector3(UnityEngine.Random.Range(-14f, 14f), 0.6f, UnityEngine.Random.Range(0f, 8f)), new Vector3(0.5f, 0.65f, 0.5f), Mat(Color.HSVToRGB(UnityEngine.Random.value, 0.45f, 1f)));
                citizens.Add(new Citizen { tr = cz.transform, c = LC + new Vector3(0, 0, 3), r = 9, speed = UnityEngine.Random.Range(0.8f, 1.6f), target = LC + new Vector3(UnityEngine.Random.Range(-14f, 14f), 0.6f, UnityEngine.Random.Range(-1f, 8f)) });
            }
        }
        readonly Dictionary<string, Transform> terminalByAcc = new Dictionary<string, Transform>();

        // ---------------------------------------------------------------- level: ACCOUNT (money lane with coin packets)
        class Coin { public Transform tr; public TxnRow tx; public float ph, speed, z, y; public bool hover; public int dir; }
        readonly List<Coin> coins = new List<Coin>();
        static readonly Color[] FormatCols = { new Color(0.4f, 0.7f, 1f), new Color(1f, 0.8f, 0.3f), new Color(0.7f, 0.5f, 1f), new Color(0.4f, 0.95f, 0.6f), new Color(1f, 0.55f, 0.55f), new Color(0.8f, 0.8f, 0.85f) };
        static Color FormatCol(string f) { return FormatCols[Mathf.Abs((f ?? "").GetHashCode()) % FormatCols.Length]; }
        bool laneReady;

        void OpenLane(AccountRow a, Action then = null) { Debug.Log("FINTWIN_INPUT account " + a.account_id); Go("..." + Short(a.account_id), Once(t => EnterLane(a, t), then)); }

        void EnterLane(AccountRow a, Action then)
        {
            curAcc = a; laneReady = false; Header("LEVEL 4 - ACCOUNT", "MONEY LANE"); list.Add(L("Loading the packets...", FSM, Dim));
            StartCoroutine(api.Get<AccountDto>("/game/lane/" + a.account_id, d =>
            {
                curLane = d; BuildLane(d); SetView(Mode.Lane, LNC + new Vector3(0, 0.5f, 0), 6f, 42f, 24f, 10f, 60f);
                Header("LEVEL 4 - ACCOUNT", "MONEY LANE"); var k = d.kyc; var w = ChipRow();
                if (k != null)
                {
                    w.Add(Chip(a.segment.ToUpper(), new Color(0.6f, 0.8f, 1f))); if (k.pep == "1") w.Add(Chip("PEP", Red, Color.white)); w.Add(Chip("RISK " + (k.risk_rating ?? "?").ToUpper(), k.risk_rating == "high" ? Red : Orange));
                    list.Add(w); list.Add(Row("W", Words(k.occupation, 3), new Color(0.8f, 0.8f, 0.9f), FSM));
                }
                int under = d.transactions.Count(t => { float v = Amt(t); return v >= 9000f && v < 10000f; });
                var order = d.transactions.OrderByDescending(t => ClueScore(t)).ThenBy(t => t.ts).Take(7).ToArray();
                list.Add(L("PACKETS - click a coin or pick:", FSM, Orange, true));
                foreach (var t in order)
                {
                    var tt = t; var b = B((done.Contains(tt.txn_id) ? "[x] " : "") + Money(tt) + "  " + Words(tt.payment_format, 2), () => OpenPacket(tt), done.Contains(tt.txn_id) ? new Color(0.1f, 0.15f, 0.2f) : (Color?)null, null, FS);
                    list.Add(b);
                }
                Quest(under > 0 ? "QUEST: SPOT THE STRUCTURING (" + under + " just under 10k)" : "QUEST: FIND THE ODD ONE"); Caption("level:account");
                laneReady = true; then?.Invoke();
            }, Err));
        }

        void BuildLane(AccountDto d)
        {
            DropScene(ref laneRoot, Mode.Lane); coins.Clear(); var rt = laneRoot.transform;
            Prim(PrimitiveType.Cube, rt, LNC + new Vector3(0, -0.2f, 0), new Vector3(60, 0.4f, 16), Mat(new Color(0.07f, 0.1f, 0.15f), true));
            var belt = Mat(new Color(0.15f, 0.2f, 0.3f), true, 0.6f);
            Prim(PrimitiveType.Cube, rt, LNC + new Vector3(0, 0.1f, -2.4f), new Vector3(44, 0.25f, 3), belt); Prim(PrimitiveType.Cube, rt, LNC + new Vector3(0, 0.1f, 2.4f), new Vector3(44, 0.25f, 3), belt);
            var dirMat = Mat(Hdr(new Color(0.3f, 0.9f, 1f), 1.4f));
            for (int i = 0; i < 9; i++) { Prim(PrimitiveType.Cube, rt, LNC + new Vector3(-18 + i * 4.5f, 0.28f, -2.4f), new Vector3(1.2f, 0.05f, 0.25f), dirMat); Prim(PrimitiveType.Cube, rt, LNC + new Vector3(-18 + i * 4.5f, 0.28f, 2.4f), new Vector3(1.2f, 0.05f, 0.25f), dirMat); }
            var snd = Prim(PrimitiveType.Cube, rt, LNC + new Vector3(-26, 3, 0), new Vector3(5, 6, 7), Mat(new Color(0.2f, 0.45f, 0.55f), true)); AddTag(snd.transform, "THIS BANK", Mode.Lane, 28, Color.white);
            var hub = Prim(PrimitiveType.Cylinder, rt, LNC + new Vector3(26, 4, 0), new Vector3(3, 4, 3), Mat(new Color(0.85f, 0.45f, 0.1f), true)); AddTag(hub.transform, "RAIL HUB", Mode.Lane, 28, Orange);
            Prim(PrimitiveType.Sphere, rt, LNC + new Vector3(26, 8.6f, 0), Vector3.one * 2.4f, Mat(Hdr(Orange, 1.5f)));
            var tx = d.transactions.OrderBy(t => t.ts).Take(26).ToArray();
            for (int i = 0; i < tx.Length; i++)
            {
                var t = tx[i]; bool outb = t.src_account == curAcc.account_id; float s = 0.9f + 0.35f * Mathf.Clamp(Mathf.Log10(Mathf.Max(Amt(t), 10f)) - 2f, 0f, 4f);
                var col = done.Contains(t.txn_id) ? new Color(0.3f, 0.35f, 0.4f) : FormatCol(t.payment_format);
                var g = Prim(PrimitiveType.Cylinder, rt, LNC, new Vector3(s, 0.09f, s), Mat(Hdr(col, 1.3f)), true); g.transform.rotation = Quaternion.Euler(90, 0, 0);
                var coin = new Coin { tr = g.transform, tx = t, ph = i * (44f / tx.Length), speed = 1.6f, z = outb ? -2.4f : 2.4f, y = 0.35f + s * 0.5f, dir = outb ? 1 : -1 };
                coins.Add(coin); var tt = t; Reg(g, (outb ? "OUT " : "IN ") + Money(tt) + "  " + Words(tt.payment_format, 2), Mode.Lane, () => OpenPacket(tt));
            }
        }

        // ---------------------------------------------------------------- clues (observable only: no ground truth is used here)
        static float Amt(TxnRow t) { float.TryParse(t.amount, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var v); return v; }
        static string Money(TxnRow t) { return Num(t.amount) + " " + t.currency; }
        string Tier(string iso) { return pinIso.TryGetValue(iso ?? "", out var p) ? p.tier : "?"; }
        float ClueScore(TxnRow t)
        {
            float s = 0, a = Amt(t);
            if (a >= 1000 && Mathf.Abs(a % 500f) < 0.01f) s += 1f;
            if (a >= 9000 && a < 10000) s += 2f;
            if (Tier(t.src_country) == "C" || Tier(t.dst_country) == "C") s += 1f;
            if (t.src_country != t.dst_country) s += 0.5f;
            return s;
        }
        List<(string txt, Color c)> Clues(TxnRow t, int hops)
        {
            var l = new List<(string, Color)>(); float a = Amt(t);
            if (a >= 1000 && Mathf.Abs(a % 500f) < 0.01f) l.Add(("ROUND AMOUNT", Orange)); if (a >= 9000 && a < 10000) l.Add(("JUST UNDER 10K", Red));
            if (Tier(t.src_country) == "C" || Tier(t.dst_country) == "C") l.Add(("RISKY COUNTRY", Red)); if (t.src_country != t.dst_country) l.Add(("CROSS-BORDER", new Color(0.6f, 0.8f, 1f)));
            if (hops >= 4) l.Add(("LONG CHAIN", Orange)); return l;
        }
        static float ClueTotal(List<(string txt, Color c)> cl)
        {
            float s = 0; foreach (var c in cl) s += c.txt == "JUST UNDER 10K" ? 2f : c.txt == "CROSS-BORDER" ? 0.5f : 1f; return s;
        }

        // ---------------------------------------------------------------- level: PACKET (hops + envelope + verdict)
        Button btnFlag, btnClear; bool verdictDone; List<(string txt, Color c)> curClues;
        Vector3[] packetPath; Comet packetComet; int hopCount; Label hopLabel;
        readonly List<Transform> stationTrs = new List<Transform>();

        void OpenPacket(TxnRow t, Action then = null) { Debug.Log("FINTWIN_INPUT packet " + t.txn_id); Go(Short(t.txn_id), Once(x => EnterPacket(t, x), then)); }

        static string BicCountry(string bic) { return bic != null && bic.Length >= 6 ? bic.Substring(4, 2) : ""; }

        void EnterPacket(TxnRow t, Action then)
        {
            curTx = t; verdictDone = false; Header("LEVEL 5 - PACKET", Money(t)); list.Add(L("Tracing the money...", FSM, Dim));
            StartCoroutine(api.Get<TxnDto>("/game/packet/" + t.txn_id, d =>
            {
                curPacket = d; var tx = d.txn ?? t;
                string[] bics = (d.rail != null && !string.IsNullOrEmpty(d.rail.correspondent_chain)) ? d.rail.correspondent_chain.Split('>') : new string[0];
                var places = new List<(string label, string iso)>();
                if (bics.Length > 0) foreach (var b in bics) places.Add((b, BicCountry(b))); else { places.Add((tx.src_country, tx.src_country)); places.Add((tx.dst_country, tx.dst_country)); }
                hopCount = places.Count; curClues = Clues(tx, hopCount);
                BuildHops(places); SetView(Mode.Hops, Vector3.zero, hopYaw, hopPitch, 14f, 8f, 28f);
                Header("LEVEL 5 - PACKET", Money(tx));
                // message envelope: unfolds field by field
                var env = new VisualElement(); env.style.backgroundColor = new Color(0.9f, 0.88f, 0.8f); env.style.paddingLeft = 16; env.style.paddingTop = 12; env.style.paddingRight = 16; env.style.paddingBottom = 6; env.style.flexShrink = 0; env.style.marginBottom = 10;
                env.style.borderTopLeftRadius = env.style.borderTopRightRadius = env.style.borderBottomLeftRadius = env.style.borderBottomRightRadius = 14;
                var msg = d.messages != null && d.messages.Length > 0 ? d.messages[0] : null;
                env.Add(L("MESSAGE  " + (msg != null ? msg.type : (d.rail != null ? d.rail.rail : tx.payment_format)), FSM, new Color(0.3f, 0.2f, 0.1f), true));
                var rows = new List<VisualElement>();
                string from = msg != null ? msg.sender_bic : (bics.Length > 0 ? bics[0] : tx.src_country), to = msg != null ? msg.receiver_bic : (bics.Length > 0 ? bics[bics.Length - 1] : tx.dst_country);
                var dk = new Color(0.18f, 0.12f, 0.06f); rows.Add(Row("F", from, new Color(0.3f, 0.7f, 0.9f), FS, dk)); rows.Add(Row("T", to, new Color(0.3f, 0.9f, 0.6f), FS, dk));
                rows.Add(Row("$", Money(tx), new Color(1f, 0.8f, 0.3f), FS, dk)); 
                if (d.rail != null && !string.IsNullOrEmpty(d.rail.rail)) rows.Add(Row("R", d.rail.rail.Replace('_', ' '), new Color(1f, 0.55f, 0.4f), FSM, dk));
                foreach (var r in rows) { r.style.display = DisplayStyle.None; env.Add(r); }
                list.Add(env); StartCoroutine(Unfold(rows));
                hopLabel = L("HOP 1/" + hopCount, FS, Orange, true); list.Add(hopLabel);
                var cw = ChipRow(); foreach (var c in curClues) cw.Add(Chip(c.txt, c.c)); if (curClues.Count == 0) cw.Add(Chip("NO CLUES", new Color(0.5f, 0.55f, 0.6f), Color.white)); list.Add(cw);
                btnFlag = B("FLAG [1]", () => Verdict(true), new Color(0.75f, 0.15f, 0.15f), Color.white, FS + 6); btnClear = B("CLEAR [2]", () => Verdict(false), new Color(0.12f, 0.5f, 0.32f), Color.white, FS + 6);
                btnFlag.style.flexGrow = 1; btnClear.style.flexGrow = 1; footer.Add(btnFlag); footer.Add(btnClear);
                Quest("QUEST: FOLLOW THE MONEY"); Caption(d.rail != null && !string.IsNullOrEmpty(d.rail.rail) ? "rail:" + d.rail.rail : "level:transaction"); then?.Invoke();
            }, Err));
        }

        IEnumerator Unfold(List<VisualElement> rows) { foreach (var r in rows) { yield return new WaitForSeconds(0.35f); r.style.display = DisplayStyle.Flex; } }

        float hopYaw = 0, hopPitch = 20;
        void BuildHops(List<(string label, string iso)> places)
        {
            if (hopsRoot != null) Destroy(hopsRoot); hopsRoot = new GameObject("Hops"); var rt = hopsRoot.transform; stationTrs.Clear();
            var mat = Mat(Hdr(Orange, 2f)); var pts = new List<Vector3>(); Vector3 mid = Vector3.zero; Vector3 prev = Vector3.zero; bool havePrev = false; int placed = 0;
            foreach (var p in places)
            {
                if (!markerByIso.TryGetValue(p.iso, out var tr)) continue; var dirv = tr.position.normalized; mid += dirv; placed++;
                var st = Prim(PrimitiveType.Sphere, rt, dirv * R * 1.02f, Vector3.one * 0.3f, mat); stationTrs.Add(st.transform); AddTagOnce(st.transform, p.label, Mode.Hops);
                if (havePrev) { float ang = Vector3.Angle(prev, dirv); if (ang > 0.5f) pts.AddRange(ArcPts(prev, dirv, 32, 0.5f)); }
                prev = dirv; havePrev = true;
            }
            if (placed > 0) { mid.Normalize(); hopPitch = Mathf.Clamp(Mathf.Asin(mid.y) * Mathf.Rad2Deg, -70, 70); hopYaw = Mathf.Atan2(-mid.x, mid.z) * Mathf.Rad2Deg; }
            if (pts.Count > 1)
            {
                var lr = new GameObject("path").AddComponent<LineRenderer>(); lr.transform.SetParent(rt, false); lr.useWorldSpace = true; lr.sharedMaterial = mat; lr.widthMultiplier = 0.06f; lr.positionCount = pts.Count; lr.SetPositions(pts.ToArray()); lr.startColor = lr.endColor = Orange;
                packetPath = pts.ToArray(); packetComet = MakeComet(rt, packetPath, new Color(1f, 1f, 0.6f), 0.11f, 0.22f); packetComet.t = 0;
            }
            else packetPath = null;
        }
        void AddTagOnce(Transform tr, string text, Mode m) { var t = AddTag(tr, text, m, 24, Color.white, true, 40f); }

        void Verdict(bool flag)
        {
            if (verdictDone || curTx == null) return; verdictDone = true; btnFlag.SetEnabled(false); btnClear.SetEnabled(false);
            Debug.Log("FINTWIN_INPUT verdict " + (flag ? "flag" : "clear"));
            StartCoroutine(api.Get<RevealDto>("/game/reveal/" + curTx.txn_id, rv =>
            {
                bool truth = rv.label == "1"; lastTruth = truth; bool ok = flag == truth; played++; if (ok) { right++; score += 100; } else score -= 50; done.Add(curTx.txn_id);
                Debug.Log($"FINTWIN_VERDICT {curTx.txn_id} flag={flag} truth={truth} ok={ok}");
                list.Add(Sep());
                ok2 = ok; Flash(ok ? Green : Red); var banner = L(ok ? (truth ? "CAUGHT IT +100" : "CORRECT CLEAR +100") : (truth ? "MISSED LAUNDERING -50" : "FALSE ALARM -50"), FSL, ok ? Green : Red, true); list.Add(banner);
                var rf = ChipRow();
                if (rv.scheme != null && rv.scheme.red_flags != null) foreach (var f in rv.scheme.red_flags) rf.Add(Chip("! " + Words(f.Replace('_', ' '), 3).ToUpper(), Red, Color.white));
                if (rv.scheme != null && rv.scheme.kind == "benign_lookalike") rf.Add(Chip("LOOK-ALIKE: LEGIT", Green));
                if (rv.typology != null && rv.typology != "") rf.Add(Chip(Words(rv.typology.Replace('_', ' '), 3).ToUpper(), new Color(0.7f, 0.6f, 1f)));
                if (rf.childCount == 0) rf.Add(Chip("ORDINARY ACTIVITY", new Color(0.5f, 0.6f, 0.7f), Color.white)); list.Add(rf);
                string key = rv.scheme != null && rv.scheme.red_flags != null && rv.scheme.red_flags.Length > 0 && cardByKey.ContainsKey("flag:" + rv.scheme.red_flags[0]) ? "flag:" + rv.scheme.red_flags[0]
                    : (!string.IsNullOrEmpty(rv.typology) && cardByKey.ContainsKey("typology:" + rv.typology) ? "typology:" + rv.typology : (truth ? "kind:laundering" : "kind:benign_lookalike"));
                Caption(key); footer.Clear(); footer.Add(B("NEXT PACKET", NextPacket, new Color(0.2f, 0.34f, 0.55f), null, FS)); footer.Add(B("BACK", Back, null, null, FS)); RefreshHud();
            }, e => { verdictDone = false; Err(e); }));
        }
        void Flash(Color c)
        {
            var f = new VisualElement(); Abs(f, 0, 0, 0, 0); f.pickingMode = PickingMode.Ignore; f.style.backgroundColor = new Color(c.r, c.g, c.b, 0.45f); root.Add(f);
            float t0 = Time.unscaledTime; shakeUntil = t0 + 0.45f; shakeAmp = ok2 ? 0.0f : 0.35f;
            f.schedule.Execute(() => { float a = 1f - (Time.unscaledTime - t0) / 0.6f; if (a <= 0) f.RemoveFromHierarchy(); else f.style.opacity = a; }).Every(16).Until(() => f.parent == null);
        }
        float shakeUntil, shakeAmp; bool ok2;
        VisualElement Sep() { var s = new VisualElement(); s.style.height = 2; s.style.backgroundColor = new Color(1, 1, 1, 0.15f); s.style.marginTop = 6; s.style.marginBottom = 10; s.style.flexShrink = 0; return s; }

        void NextPacket()
        {
            if (curLane == null) return;
            var nxt = curLane.transactions.Where(t => !done.Contains(t.txn_id)).OrderByDescending(ClueScore).FirstOrDefault();
            if (nxt == null) { Back(); return; }
            stack.RemoveAt(stack.Count - 1); OpenPacket(nxt);
        }

        // ---------------------------------------------------------------- lessons (1-line captions from the RegTech KB) + glossary
        void LoadLessons()
        {
            try { lessons = JsonUtility.FromJson<LessonsDto>(File.ReadAllText(Path.Combine(Application.streamingAssetsPath, "lessons.json"))); foreach (var cs in lessons.cards) cardByKey[cs.key] = cs.items; }
            catch (Exception e) { Debug.LogError("lessons.json not loaded: " + e.Message); }
        }
        static string FirstLine(string s, int max = 96)
        {
            if (string.IsNullOrEmpty(s)) return ""; s = s.Replace('\n', ' ').Trim(); int i = s.IndexOf(". "); if (i > 20 && i < max) s = s.Substring(0, i + 1);
            return s.Length > max ? s.Substring(0, max - 1).TrimEnd() + "..." : s;
        }
        void Caption(string key)
        {
            if (!cardByKey.TryGetValue(key, out var cs) || cs == null || cs.Length == 0) { capCard.style.display = DisplayStyle.None; return; }
            var c = cs[0]; string full = !string.IsNullOrEmpty(c.plain) ? c.plain : c.text; capCard.style.display = DisplayStyle.Flex;
            string head = (c.kind != "excerpt" && !string.IsNullOrEmpty(c.term)) ? c.term.ToUpper() + ": " : "";
            capL.text = head + FirstLine(full); bool expanded = false; capTag.text = "KB " + c.module + "   [tap for more]";
            capCard.UnregisterCallback<ClickEvent>(OnCapClick); capClick = () =>
            {
                if (expanded) return; expanded = true; capL.text = head + FirstLine(full, 260); capTag.text = "KB " + c.module + " - " + (c.moduleTitle ?? "");
            };
            capCard.RegisterCallback<ClickEvent>(OnCapClick);
        }
        Action capClick; void OnCapClick(ClickEvent e) { capClick?.Invoke(); }

        void ShowGlossary()
        {
            Debug.Log("FINTWIN_INPUT glossary"); if (stack.Count > 0 && stack[stack.Count - 1].name == "LEARN") return;
            Go("LEARN", () =>
            {
                Header("GLOSSARY", "LEARN"); if (lessons == null) return;
                var tf = new TextField(); tf.style.flexShrink = 0; tf.style.marginBottom = 8; var input = tf.Q(className: "unity-base-text-field__input") ?? tf;
                input.style.backgroundColor = new Color(0.12f, 0.17f, 0.26f); input.style.color = Color.white; input.style.fontSize = FS; input.style.paddingTop = 10; input.style.paddingBottom = 10; list.Add(tf);
                var results = new VisualElement(); results.style.flexShrink = 0; list.Add(results);
                void Refresh(string q)
                {
                    results.Clear(); q = (q ?? "").Trim().ToLowerInvariant(); int shown = 0;
                    foreach (var g in lessons.glossary)
                    {
                        if (q.Length > 0 && !(g.term.ToLowerInvariant().Contains(q) || (g.expansion ?? "").ToLowerInvariant().Contains(q))) continue; if (shown++ >= 12) break;
                        var gg = g; var line = L(FirstLine(gg.plain, 110) + "  [" + gg.module + "]", FSM, Dim); line.style.display = DisplayStyle.None; line.style.marginBottom = 8;
                        results.Add(B(gg.term, () => line.style.display = line.style.display.value == DisplayStyle.None ? DisplayStyle.Flex : DisplayStyle.None, null, null, FS)); results.Add(line);
                    }
                }
                Refresh(""); tf.RegisterValueChangedCallback(e => Refresh(e.newValue)); Quest("");
            });
        }

        // ---------------------------------------------------------------- input / update
        void Update()
        {
            if (Time.unscaledTime > nextDiag) { nextDiag = Time.unscaledTime + 4f; var mm = Mouse.current; Debug.Log($"FINTWIN_DIAG focused={Application.isFocused} mouse={(mm != null)} kb={(Keyboard.current != null)} devices={InputSystem.devices.Count} pos={(mm != null ? mm.position.ReadValue().ToString() : "-")} screen={Screen.width}x{Screen.height} mode={Screen.fullScreenMode}"); }
            var kb = Keyboard.current; var mouse = Mouse.current;
            if (kb != null)
            {
                bool typing = root != null && root.focusController != null && root.focusController.focusedElement is TextField;
                if (!typing)
                {
                    if (kb.escapeKey.wasPressedThisFrame || kb.backspaceKey.wasPressedThisFrame) { if (autoOn) StopAuto(); Back(); }
                    if (kb.hKey.wasPressedThisFrame) { if (autoOn) StopAuto(); Home(); }
                    if (kb.fKey.wasPressedThisFrame) ToggleFull();
                    if (kb.aKey.wasPressedThisFrame) ToggleAuto();
                    if (kb.spaceKey.wasPressedThisFrame && autoOn) { paused = !paused; Narr(paused ? "Paused" : "Resumed"); RefreshHud(); }
                    if (kb.digit1Key.wasPressedThisFrame && btnFlag != null && mode == Mode.Hops) Verdict(true);
                    if (kb.digit2Key.wasPressedThisFrame && btnClear != null && mode == Mode.Hops) Verdict(false);
                    if (kb.nKey.wasPressedThisFrame && verdictDone) NextPacket();
                }
            }
            if (mouse != null)
            {
                Vector2 mp = mouse.position.ReadValue(); bool overUi = OverUi(mp);
                if (mouse.leftButton.wasPressedThisFrame) Debug.Log("FINTWIN_INPUT mouse-down overUi=" + overUi);
                if (mouse.leftButton.wasPressedThisFrame && autoOn) StopAuto();
                if (mouse.leftButton.wasPressedThisFrame && !overUi) { pressing = true; dragged = false; pressPos = mp; }
                if (pressing && mouse.leftButton.isPressed)
                {
                    Vector2 dl = mouse.delta.ReadValue();
                    if ((mp - pressPos).sqrMagnitude > 25f && !dragged) { dragged = true; Debug.Log("FINTWIN_INPUT drag-start"); }
                    if (dragged) { float sc = Mathf.Clamp(dist / 16f, 0.3f, 1.2f); tYaw -= dl.x * 0.25f * sc; tPitch = Mathf.Clamp(tPitch - dl.y * 0.25f * sc, mode == Mode.World || mode == Mode.Hops ? -85f : 8f, mode == Mode.World || mode == Mode.Hops ? 85f : 80f); }
                }
                if (mouse.leftButton.wasReleasedThisFrame) { if (pressing && !dragged) TryClick(mp); pressing = false; }
                if (!overUi)
                {
                    float sc = mouse.scroll.ReadValue().y;
                    if (Mathf.Abs(sc) > 0.01f) { Debug.Log("FINTWIN_INPUT scroll " + sc); tDist = Mathf.Clamp(tDist * (1f - Mathf.Sign(sc) * 0.08f), minD, maxD); }
                    Hover(mp);
                }
                else { tipBox.style.display = DisplayStyle.None; ClearHover(); }
            }
            Animate(); CamStep(); if (root != null && root.panel != null) UpdateTags();
        }

        float nextDiag;
        bool Raycast(Vector2 mp, out Hit hit)
        {
            hit = null; var ray = cam.ScreenPointToRay(mp);
            foreach (var h in Physics.RaycastAll(ray, 500f).OrderBy(x => x.distance))
            {
                if (!hits.TryGetValue(h.collider, out var hh) || hh.mode != mode) continue;
                if (hh.globe && Vector3.Dot(h.point.normalized, cam.transform.position.normalized) < 0.1f) continue;
                hit = hh; return true;
            }
            return false;
        }
        void ClearHover() { foreach (var c in coins) c.hover = false; }
        void Hover(Vector2 mp)
        {
            ClearHover();
            if (!pressing && Raycast(mp, out var h))
            {
                tipL.text = h.label; tipBox.style.display = DisplayStyle.Flex; var pp = RuntimePanelUtils.ScreenToPanel(root.panel, new Vector2(mp.x, Screen.height - mp.y));
                tipBox.style.left = Mathf.Min(pp.x + 24, 1500); tipBox.style.top = pp.y + 24;
                foreach (var c in coins) if (c.tr == h.tr) c.hover = true;
            }
            else tipBox.style.display = DisplayStyle.None;
        }
        void TryClick(Vector2 mp) { if (Raycast(mp, out var h)) { Debug.Log("FINTWIN_INPUT click " + h.label); h.click?.Invoke(); } else Debug.Log("FINTWIN_INPUT click-miss"); }

        void Animate()
        {
            float t = Time.time;
            for (int i = 0; i < hubPins.Count; i++) if (hubPins[i] != null) hubPins[i].localScale = Vector3.one * hubBase[i] * (1f + 0.25f * Mathf.Sin(t * 3f + i));
            foreach (var c in comets) if (c.tr != null) { c.t = Mathf.Repeat(c.t + c.speed * Time.deltaTime, 1f); c.tr.position = Sample(c.pts, c.t); }
            if (packetComet != null && packetComet.tr != null && packetPath != null)
            {
                packetComet.t = Mathf.Repeat(packetComet.t + 0.22f * Time.deltaTime, 1f); packetComet.tr.position = Sample(packetPath, packetComet.t);
                if (hopLabel != null && hopCount > 1) hopLabel.text = "HOP " + (Mathf.Min(hopCount, 1 + Mathf.FloorToInt(packetComet.t * (hopCount - 1) + 0.5f))) + "/" + hopCount;
            }
            if (hubSpin != null) hubSpin.Rotate(0, 60f * Time.deltaTime, 0);
            foreach (var cz in citizens)
            {
                if (cz.tr == null) continue; var p = cz.tr.position; var to = cz.target - p; to.y = 0;
                if (to.magnitude < 0.5f) { var o = UnityEngine.Random.insideUnitCircle * cz.r; cz.target = new Vector3(cz.c.x + o.x, 0.6f, cz.c.z + o.y); }
                else { p += to.normalized * cz.speed * Time.deltaTime; p.y = 0.6f + 0.06f * Mathf.Abs(Mathf.Sin(t * 6f + cz.speed)); cz.tr.position = p; }
            }
            foreach (var c in coins)
            {
                if (c.tr == null) continue; if (!c.hover) c.ph += c.speed * Time.deltaTime;
                float x = Mathf.Repeat(c.ph, 44f) - 22f; if (c.dir < 0) x = -x; c.tr.position = LNC + new Vector3(x, c.y, c.z); c.tr.Rotate(0, 0, 120f * Time.deltaTime, Space.Self);
            }
        }
        static Vector3 Sample(Vector3[] pts, float t) { float f = t * (pts.Length - 1); int i = Mathf.Min((int)f, pts.Length - 2); return Vector3.Lerp(pts[i], pts[i + 1], f - i); }

        // ---------------------------------------------------------------- fullscreen: maximized window (never the native macOS fullscreen Space, which could strand the player)
        void ToggleFull()
        {
            Screen.fullScreenMode = Screen.fullScreenMode == FullScreenMode.Windowed ? FullScreenMode.MaximizedWindow : FullScreenMode.Windowed;
            Debug.Log("FINTWIN_FULL " + Screen.fullScreenMode + " " + Screen.width + "x" + Screen.height);
        }

        // ---------------------------------------------------------------- scripted agent-gamer (autoplay): same Open*/Verdict paths as a human click
        bool autoOn, paused; Coroutine autoCo; int autoRight, autoN;
        void ToggleAuto() { if (autoOn) StopAuto(); else StartAuto(); }
        void StartAuto() { if (autoOn || world == null) return; autoOn = true; paused = false; Debug.Log("FINTWIN_AUTO start"); autoCo = StartCoroutine(AutoRun()); RefreshHud(); }
        void StopAuto()
        {
            if (!autoOn) return; autoOn = false; paused = false; if (autoCo != null) StopCoroutine(autoCo); cursor.style.display = DisplayStyle.None; narrBox.style.display = DisplayStyle.None; Debug.Log("FINTWIN_AUTO stop"); RefreshHud();
        }
        void Narr(string s) { narrL.text = "SCRIPTED AGENT: " + s; narrBox.style.display = DisplayStyle.Flex; Debug.Log("FINTWIN_AUTO " + s); }
        IEnumerator Wait(float s) { float t = 0; while (t < s) { if (!paused) t += Time.deltaTime; yield return null; } }
        IEnumerator Until(Func<bool> f, float timeout = 20f) { float t = 0; while (!f() && t < timeout) { if (!paused) t += Time.deltaTime; yield return null; } }
        IEnumerator CursorTo(Vector2 target)
        {
            cursor.style.display = DisplayStyle.Flex; Vector2 a = new Vector2(cursor.resolvedStyle.left, cursor.resolvedStyle.top); if (a == Vector2.zero) a = new Vector2(900, 600);
            for (float t = 0; t < 1f; t += Time.deltaTime / 0.9f) { if (paused) { yield return null; continue; } float e = t * t * (3 - 2 * t); var p = Vector2.Lerp(a, target, e); cursor.style.left = p.x - 22; cursor.style.top = p.y - 22; yield return null; }
            cursor.style.left = target.x - 22; cursor.style.top = target.y - 22; cursor.style.scale = new Scale(new Vector2(1.6f, 1.6f)); yield return Wait(0.18f); cursor.style.scale = new Scale(Vector2.one);
        }
        IEnumerator CursorToWorld(Vector3 w) { yield return CursorTo(P(w)); }
        IEnumerator CursorToEl(VisualElement e) { yield return CursorTo(e.worldBound.center); }

        IEnumerator AutoRun()
        {
            Narr("Starting a mission"); autoRight = 0; autoN = 0; Home(); yield return Wait(1.2f);
            yield return Until(() => cases != null && cases.cases != null); if (cases == null) { Narr("No cases"); StopAuto(); yield break; }
            var cs = cases.cases[caseIx++ % cases.cases.Length]; if (!pinIso.TryGetValue(cs.country, out var pin)) { StopAuto(); yield break; }
            Narr("Choosing a country"); yield return CursorToWorld(markerByIso[pin.iso2].position); bool ready = false; OpenCountry(pin, () => ready = true); yield return Until(() => ready); yield return Wait(1.2f);
            var bank = curCountry.banks.FirstOrDefault(b => b.bank_id == cs.bank_id); if (bank == null) { StopAuto(); yield break; }
            Narr("Entering the bank"); if (buildingByBank.TryGetValue(bank.bank_id, out var bt)) yield return CursorToWorld(bt.position + Vector3.up * 3f); ready = false; OpenBank(bank, () => ready = true); yield return Until(() => ready); yield return Wait(1.2f);
            var acc = curBankDto.accounts.FirstOrDefault(a => a.account_id == cs.account_id) ?? curBankDto.accounts[0];
            Narr("Opening a terminal"); if (terminalByAcc.TryGetValue(acc.account_id, out var tt)) yield return CursorToWorld(tt.position + Vector3.up * 1f); ready = false; OpenLane(acc, () => ready = true); yield return Until(() => ready); yield return Wait(1.4f);
            var picks = curLane.transactions.OrderByDescending(ClueScore).Take(3).ToArray(); Narr("Scanning packets by clues");
            foreach (var tx in picks)
            {
                if (!autoOn) yield break; var coin = coins.FirstOrDefault(c => c.tx.txn_id == tx.txn_id);
                if (coin != null) { coin.hover = true; yield return CursorToWorld(coin.tr.position); coin.hover = false; }
                ready = false; OpenPacket(tx, () => ready = true); yield return Until(() => ready); Narr("Following the money"); yield return Wait(3f);
                bool flag = ClueTotal(curClues) >= 2f; Narr(flag ? "Clues stack up: flag" : "Few clues: clear");
                yield return CursorToEl(flag ? btnFlag : btnClear); Verdict(flag); yield return Until(() => done.Contains(tx.txn_id)); autoN++; if (flag == (done.Contains(tx.txn_id) && lastTruth)) autoRight++; yield return Wait(2.6f);
                ready = false; yield return CursorToEl(backBtn); Back(); yield return Until(() => laneReady); yield return Wait(0.8f);
            }
            Narr($"Done: {right}/{played} right. Heuristic only"); yield return Wait(4f); StopAuto();
        }
        bool lastTruth = false;

        // ---------------------------------------------------------------- helpers
        static string F(string v, string fmt = "0.##") { return float.TryParse(v, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var f) ? f.ToString(fmt, System.Globalization.CultureInfo.InvariantCulture) : v; }
        static string Num(string v) { return float.TryParse(v, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var f) ? (f >= 10000 ? f.ToString("#,0", System.Globalization.CultureInfo.InvariantCulture) : f.ToString("0.##", System.Globalization.CultureInfo.InvariantCulture)) : v; }
        static string Short(string id) { return id.Length > 6 ? id.Substring(id.Length - 6) : id; }
        static string Words(string s, int n) { if (string.IsNullOrEmpty(s)) return ""; var w = s.Replace('_', ' ').Split(new[] { ' ' }, StringSplitOptions.RemoveEmptyEntries); return string.Join(" ", w.Take(n)); }
    }
}
