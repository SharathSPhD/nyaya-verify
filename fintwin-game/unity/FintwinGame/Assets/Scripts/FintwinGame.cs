using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.UIElements;

namespace Fintwin
{
    /// Slice 1 of the Fintwin game: a 3D globe over real twin data (engine API), with a drill-down
    /// world -> country -> bank -> account -> transaction (rail, ISO 20022 / MT message, scheme red flags).
    /// Everything is built at runtime so the scene needs no authoring.
    public class FintwinGame : MonoBehaviour
    {
        const float GlobeR = 5f;
        const float PanelW = 480f;
        const float BarH = 44f;

        [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
        static void Boot()
        {
            if (FindAnyObjectByType<FintwinGame>() != null) return;
            new GameObject("FintwinGame").AddComponent<FintwinGame>();
        }

        FintwinApi api;
        Camera cam;
        Transform globe;
        readonly Dictionary<Collider, CountryPin> pinByCollider = new Dictionary<Collider, CountryPin>();
        readonly Dictionary<string, Transform> markerByIso = new Dictionary<string, Transform>();

        // camera orbit state (degrees); distance in world units
        float yaw = 20f, pitch = 15f, dist = 16f;
        float tYaw = 20f, tPitch = 15f, tDist = 16f;
        Vector2 pressPos; bool pressing, dragged;

        // UI
        VisualElement root, bar, panel, tooltipBox;
        Label tooltip, panelTitle, panelHelp, status;
        ScrollView list;
        bool panelOpen;
        string worldInfo = "";

        struct Crumb { public string label; public Action show; }
        readonly List<Crumb> trail = new List<Crumb>();

        WorldDto world;

        void Awake()
        {
            api = gameObject.AddComponent<FintwinApi>();
            var url = Environment.GetEnvironmentVariable("FINTWIN_API");
            if (!string.IsNullOrEmpty(url)) api.baseUrl = url;
            BuildScene();
            BuildUi();
        }

        void Start()
        {
            SetStatus("Loading the world from the engine API...");
            StartCoroutine(api.Get<WorldDto>("/game/world", w =>
            {
                world = w;
                BuildMarkers();
                int hubs = 0, withAcc = 0;
                foreach (var c in w.countries) { if (c.hub) hubs++; if (c.accounts > 0) withAcc++; }
                worldInfo = $"{w.countries.Length} countries - {withAcc} with accounts - {hubs} financial hubs (orange)";
                SetStatus(worldInfo + ". Drag to rotate, scroll to zoom, click a marker.");
                var tour = Environment.GetEnvironmentVariable("FINTWIN_TOUR");
                if (!string.IsNullOrEmpty(tour)) StartCoroutine(Tour(tour));
            }, err => SetStatus("ENGINE ERROR: " + err)));
        }

        // ---------------------------------------------------------------- scene
        static Shader Sh(string n) { return Shader.Find(n) ?? Shader.Find("Universal Render Pipeline/Unlit") ?? Shader.Find("Sprites/Default"); }

        static Material Mat(Color c, bool lit = false)
        {
            var m = new Material(Sh(lit ? "Universal Render Pipeline/Lit" : "Universal Render Pipeline/Unlit"));
            if (m.HasProperty("_BaseColor")) m.SetColor("_BaseColor", c);
            m.color = c;
            return m;
        }

        static Vector3 Dir(float latDeg, float lonDeg)
        {
            float la = latDeg * Mathf.Deg2Rad, lo = lonDeg * Mathf.Deg2Rad;
            // Unity is left-handed: the camera's right is -x, so east (+lon) lives on -x to read like a normal map
            return new Vector3(-Mathf.Cos(la) * Mathf.Sin(lo), Mathf.Sin(la), Mathf.Cos(la) * Mathf.Cos(lo));
        }

        void BuildScene()
        {
            cam = Camera.main;
            if (cam == null) { var go = new GameObject("Main Camera") { tag = "MainCamera" }; cam = go.AddComponent<Camera>(); go.AddComponent<AudioListener>(); }
            cam.clearFlags = CameraClearFlags.SolidColor;
            cam.backgroundColor = new Color(0.02f, 0.03f, 0.06f);
            cam.nearClipPlane = 0.1f;

            var g = GameObject.CreatePrimitive(PrimitiveType.Sphere);
            g.name = "Globe"; g.transform.localScale = Vector3.one * GlobeR * 2f;
            Destroy(g.GetComponent<Collider>());
            g.GetComponent<Renderer>().sharedMaterial = Mat(new Color(0.05f, 0.11f, 0.2f));
            globe = g.transform;

            // graticule (latitude/longitude lines) so rotation is readable
            var gridMat = Mat(new Color(0.2f, 0.4f, 0.65f, 1f));
            for (int lat = -60; lat <= 60; lat += 30) GridLine("lat" + lat, 96, i => Dir(lat, i * 360f / 96f));
            for (int lon = 0; lon < 360; lon += 30) GridLine("lon" + lon, 64, i => Dir(-90f + i * 180f / 64f, lon));
            void GridLine(string n, int segs, Func<int, Vector3> pt)
            {
                var o = new GameObject(n); o.transform.SetParent(globe, false);
                var lr = o.AddComponent<LineRenderer>(); lr.useWorldSpace = false;
                lr.widthMultiplier = 0.015f; lr.sharedMaterial = gridMat; lr.positionCount = segs + 1;
                lr.startColor = lr.endColor = new Color(0.2f, 0.4f, 0.65f);
                // positions are in the globe's local space, which is scaled by 2*GlobeR, so use radius 0.5 there
                for (int i = 0; i <= segs; i++) lr.SetPosition(i, pt(i) * 0.501f);
                lr.widthMultiplier = 0.0015f;
            }
        }

        Material hubMat, normalMat, emptyMat, selMat;

        void BuildMarkers()
        {
            hubMat = Mat(new Color(1f, 0.55f, 0.1f));
            normalMat = Mat(new Color(0.2f, 0.85f, 0.95f));
            emptyMat = Mat(new Color(0.45f, 0.5f, 0.58f));
            selMat = Mat(new Color(1f, 1f, 1f));
            var pins = new GameObject("Pins").transform; // unscaled parent so pin sizes are in world units
            foreach (var c in world.countries)
            {
                var m = GameObject.CreatePrimitive(PrimitiveType.Sphere);
                m.name = "pin_" + c.iso2;
                m.transform.SetParent(pins, true);
                m.transform.position = Dir(c.lat, c.lon) * GlobeR;
                // size by account count (sqrt keeps big hubs from swallowing the map); empty countries stay small
                float s = 0.06f + 0.035f * Mathf.Sqrt(c.accounts) + (c.hub ? 0.04f : 0f);
                m.transform.localScale = Vector3.one * Mathf.Min(s, 0.3f);
                m.GetComponent<Renderer>().sharedMaterial = c.hub ? hubMat : (c.accounts > 0 ? normalMat : emptyMat);
                var col = m.GetComponent<Collider>();
                ((SphereCollider)col).radius = 0.5f * Mathf.Max(1f, 0.22f / m.transform.localScale.x); // forgiving click target
                pinByCollider[col] = c;
                markerByIso[c.iso2] = m.transform;
            }
        }

        // ---------------------------------------------------------------- input / camera
        void Update()
        {
            var mouse = Mouse.current;
            if (mouse == null) return;
            Vector2 mp = mouse.position.ReadValue();
            bool overUi = OverUi(mp);

            if (mouse.leftButton.wasPressedThisFrame && !overUi) { pressing = true; dragged = false; pressPos = mp; }
            if (pressing && mouse.leftButton.isPressed)
            {
                Vector2 d = mouse.delta.ReadValue();
                if ((mp - pressPos).sqrMagnitude > 25f) dragged = true;
                if (dragged)
                {
                    tYaw -= d.x * 0.25f * Mathf.Clamp(dist / 16f, 0.25f, 1.2f);
                    tPitch = Mathf.Clamp(tPitch - d.y * 0.25f * Mathf.Clamp(dist / 16f, 0.25f, 1.2f), -85f, 85f);
                }
            }
            if (mouse.leftButton.wasReleasedThisFrame)
            {
                if (pressing && !dragged) TryPick(mp);
                pressing = false;
            }
            if (!overUi)
            {
                float sc = mouse.scroll.ReadValue().y;
                if (Mathf.Abs(sc) > 0.01f) tDist = Mathf.Clamp(tDist * (1f - Mathf.Sign(sc) * 0.08f), 7.2f, 30f);
                UpdateHover(mp);
            }
            else tooltipBox.style.display = DisplayStyle.None;

            float k = 1f - Mathf.Exp(-6f * Time.deltaTime);
            yaw = Mathf.LerpAngle(yaw, tYaw, k); pitch = Mathf.Lerp(pitch, tPitch, k); dist = Mathf.Lerp(dist, tDist, k);
            // camera sits on the direction (lat=pitch, lon=yaw) looking at the origin
            cam.transform.position = Dir(pitch, yaw) * dist;
            cam.transform.rotation = Quaternion.LookRotation(-cam.transform.position.normalized, Vector3.up);
        }

        bool OverUi(Vector2 mp)
        {
            if (mp.y > Screen.height - BarH) return true;
            if (panelOpen && mp.x > Screen.width - PanelW) return true;
            return false;
        }

        bool Raycast(Vector2 mp, out CountryPin pin)
        {
            pin = null;
            var ray = cam.ScreenPointToRay(mp);
            if (!Physics.Raycast(ray, out var hit, 200f)) return false;
            // ignore pins on the far side of the globe
            if (Vector3.Dot(hit.point.normalized, cam.transform.position.normalized) < 0.1f) return false;
            return pinByCollider.TryGetValue(hit.collider, out pin);
        }

        void UpdateHover(Vector2 mp)
        {
            if (world == null) return;
            if (Raycast(mp, out var pin) && !pressing)
            {
                tooltip.text = $"{pin.name} ({pin.iso2})  {pin.banks} banks - {pin.accounts} accounts" + (pin.hub ? "  [hub]" : "");
                tooltipBox.style.display = DisplayStyle.Flex;
                tooltipBox.style.left = Mathf.Min(mp.x + 14f, Screen.width - 340f);
                tooltipBox.style.top = Screen.height - mp.y + 14f;
            }
            else tooltipBox.style.display = DisplayStyle.None;
        }

        void TryPick(Vector2 mp)
        {
            if (world == null) return;
            if (Raycast(mp, out var pin)) OpenCountry(pin, true);
        }

        void FlyTo(CountryPin p)
        {
            tYaw = p.lon; tPitch = Mathf.Clamp(p.lat, -70f, 70f); tDist = 11f;
            // keep shortest angular path
            yaw = tYaw + Mathf.DeltaAngle(tYaw, yaw);
        }

        // ---------------------------------------------------------------- UI plumbing
        static Label L(string t, int size = 14, Color? c = null, bool bold = false)
        {
            var l = new Label(t);
            l.style.fontSize = size; l.style.color = c ?? new Color(0.9f, 0.93f, 0.97f);
            l.style.whiteSpace = WhiteSpace.Normal; l.style.flexShrink = 0;
            if (bold) l.style.unityFontStyleAndWeight = FontStyle.Bold;
            return l;
        }

        static Button Btn(string t, Action a, Color? bg = null, Color? fg = null)
        {
            var b = new Button(a) { text = t };
            b.style.unityTextAlign = TextAnchor.MiddleLeft;
            b.style.whiteSpace = WhiteSpace.Normal; b.style.flexShrink = 0;
            b.style.fontSize = 14; b.style.paddingTop = 7; b.style.paddingBottom = 7; b.style.paddingLeft = 10;
            b.style.marginBottom = 3; b.style.marginLeft = 0; b.style.marginRight = 0;
            b.style.backgroundColor = bg ?? new Color(0.13f, 0.19f, 0.29f);
            b.style.color = fg ?? new Color(0.9f, 0.95f, 1f);
            b.style.borderTopWidth = b.style.borderBottomWidth = b.style.borderLeftWidth = b.style.borderRightWidth = 0;
            return b;
        }

        void BuildUi()
        {
            var ps = ScriptableObject.CreateInstance<PanelSettings>();
            ps.scaleMode = PanelScaleMode.ConstantPixelSize; ps.scale = 1f;
            ps.themeStyleSheet = ScriptableObject.CreateInstance<ThemeStyleSheet>(); // empty theme: all styling is inline
            var go = new GameObject("UI"); go.transform.SetParent(transform);
            var doc = go.AddComponent<UIDocument>(); doc.panelSettings = ps;
            root = doc.rootVisualElement;
            root.style.position = Position.Absolute; root.style.left = 0; root.style.right = 0; root.style.top = 0; root.style.bottom = 0;
            root.pickingMode = PickingMode.Ignore;

            bar = new VisualElement();
            bar.style.position = Position.Absolute; bar.style.left = 0; bar.style.right = 0; bar.style.top = 0; bar.style.height = BarH;
            bar.style.flexDirection = FlexDirection.Row; bar.style.alignItems = Align.Center; bar.style.paddingLeft = 10;
            bar.style.backgroundColor = new Color(0.04f, 0.06f, 0.1f, 0.95f);
            root.Add(bar);

            panel = new VisualElement();
            panel.style.position = Position.Absolute; panel.style.right = 0; panel.style.top = BarH; panel.style.bottom = 0; panel.style.width = PanelW;
            panel.style.backgroundColor = new Color(0.05f, 0.08f, 0.13f, 0.96f);
            panel.style.paddingLeft = 14; panel.style.paddingRight = 14; panel.style.paddingTop = 12; panel.style.paddingBottom = 10;
            panel.style.display = DisplayStyle.None;
            root.Add(panel);
            panelTitle = L("", 20, new Color(1f, 1f, 1f), true); panel.Add(panelTitle);
            panelHelp = L("", 12, new Color(0.62f, 0.72f, 0.85f)); panelHelp.style.marginBottom = 8; panel.Add(panelHelp);
            list = new ScrollView(ScrollViewMode.Vertical); list.style.flexGrow = 1; panel.Add(list);

            status = L("", 13, new Color(0.75f, 0.85f, 0.95f));
            status.style.position = Position.Absolute; status.style.left = 12; status.style.bottom = 10; status.style.right = 12;
            status.pickingMode = PickingMode.Ignore;
            root.Add(status);

            tooltipBox = new VisualElement();
            tooltipBox.style.position = Position.Absolute; tooltipBox.style.backgroundColor = new Color(0f, 0f, 0f, 0.8f);
            tooltipBox.style.paddingLeft = tooltipBox.style.paddingRight = 8; tooltipBox.style.paddingTop = tooltipBox.style.paddingBottom = 4;
            tooltipBox.style.display = DisplayStyle.None; tooltipBox.pickingMode = PickingMode.Ignore;
            tooltip = L("", 13); tooltipBox.Add(tooltip); root.Add(tooltipBox);

            trail.Add(new Crumb { label = "World", show = ShowWorld });
            RenderBar();
        }

        void SetStatus(string s) { if (status != null) status.text = s; }

        void RenderBar()
        {
            bar.Clear();
            var title = L("FINTWIN", 16, new Color(1f, 0.6f, 0.15f), true); title.style.marginRight = 14; bar.Add(title);
            for (int i = 0; i < trail.Count; i++)
            {
                int idx = i;
                bool last = i == trail.Count - 1;
                var b = Btn(trail[i].label, () => GoCrumb(idx), last ? new Color(0.2f, 0.35f, 0.55f) : new Color(0.1f, 0.14f, 0.22f));
                b.style.marginRight = 2; b.style.paddingTop = 4; b.style.paddingBottom = 4; b.style.paddingRight = 10; b.style.marginBottom = 0;
                bar.Add(b);
                if (!last) { var sep = L(">", 14, new Color(0.5f, 0.6f, 0.75f)); sep.style.marginLeft = 2; sep.style.marginRight = 4; bar.Add(sep); }
            }
        }

        void GoCrumb(int idx)
        {
            var target = trail[idx];
            trail.RemoveRange(idx, trail.Count - idx); // the level's show() re-adds itself
            target.show();
        }

        void Push(string label, Action show)
        {
            trail.Add(new Crumb { label = label, show = show });
            RenderBar();
        }

        void Header(string title, string help)
        {
            panelOpen = true; panel.style.display = DisplayStyle.Flex;
            panelTitle.text = title; panelHelp.text = help;
            list.Clear();
        }

        void ShowWorld()
        {
            trail.Clear(); trail.Add(new Crumb { label = "World", show = ShowWorld }); RenderBar();
            panelOpen = false; panel.style.display = DisplayStyle.None;
            tDist = 16f; tPitch = 15f;
            SetStatus(worldInfo + ". Drag to rotate, scroll to zoom, click a marker.");
        }

        Label Fact(string k, string v)
        {
            var l = L($"{k}: {v}", 13, new Color(0.8f, 0.86f, 0.93f)); l.style.marginBottom = 2; return l;
        }

        static string F(string v, string fmt = "0.##")
        {
            return float.TryParse(v, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.InvariantCulture, out var f)
                ? f.ToString(fmt, System.Globalization.CultureInfo.InvariantCulture) : v;
        }

        // ---------------------------------------------------------------- levels
        void OpenCountry(CountryPin pin, bool push)
        {
            if (push) { trail.Clear(); trail.Add(new Crumb { label = "World", show = ShowWorld }); }
            FlyTo(pin);
            Action show = () => OpenCountry(pin, false);
            trail.Add(new Crumb { label = pin.name, show = show });
            RenderBar();
            Header(pin.name + " (" + pin.iso2 + ")", "COUNTRY - the socio-economic backdrop. Banks here inherit these conditions: wealth, inclusion, remittance reliance and sanctions exposure shape where financial crime shows up.");
            list.Add(L("Loading banks...", 13));
            SetStatus("Country " + pin.name);
            StartCoroutine(api.Get<CountryDto>("/game/country/" + pin.iso2, d =>
            {
                list.Clear();
                var c = d.country;
                list.Add(Fact("Region", c.region)); list.Add(Fact("Income group", c.income_group));
                list.Add(Fact("GDP per capita (USD)", F(c.gdp_pc, "0")));
                list.Add(Fact("Population", F(c.pop, "0")));
                list.Add(Fact("Gini (inequality)", c.gini)); list.Add(Fact("Financial inclusion %", F(c.findex, "0.0")));
                list.Add(Fact("Internet users %", F(c.internet, "0.0"))); list.Add(Fact("Remittances % of GDP", F(c.remit_gdp)));
                list.Add(Fact("Trade % of GDP", F(c.trade_gdp, "0.0")));
                list.Add(Fact("Sanctions-list entries", c.sanction_entries)); list.Add(Fact("Risk tier / exposure", c.tier + " / " + c.exposure));
                list.Add(Fact("Financial hub", c.hub));
                var h = L($"BANKS ({d.banks.Length}) - click one", 13, new Color(1f, 0.6f, 0.15f), true); h.style.marginTop = 10; h.style.marginBottom = 4; list.Add(h);
                foreach (var b in d.banks)
                {
                    var bank = b;
                    list.Add(Btn($"{bank.bic}   -   {bank.accounts} account(s)   -   screening quality {F(bank.screening_quality)}", () => OpenBank(pin, bank)));
                }
                if (d.banks.Length == 0) list.Add(L("No banks in this country in the twin release.", 13));
            }, err => { list.Clear(); list.Add(L("ENGINE ERROR: " + err, 13, Color.red)); }));
        }

        void OpenBank(CountryPin pin, BankRow bank)
        {
            trail.Add(new Crumb { label = bank.bic, show = () => OpenBank(pin, bank) }); RenderBar();
            Header("Bank " + bank.bic, "BANK - a regulated institution. Screening quality is how well it catches sanctioned names; ISO 20022 native banks exchange richer, structured messages than legacy SWIFT MT banks.");
            list.Add(Fact("Bank id", bank.bank_id)); list.Add(Fact("Size index", F(bank.size)));
            list.Add(Fact("Screening quality", F(bank.screening_quality)));
            list.Add(Fact("ISO 20022 native", bank.iso20022_native == "1" ? "yes" : "no (MT)"));
            list.Add(Fact("Synthetic test BIC", bank.synthetic_test_bic == "1" ? "yes (not a real institution)" : "no"));
            list.Add(L("Loading accounts...", 13));
            SetStatus("Bank " + bank.bic);
            StartCoroutine(api.Get<BankDto>("/game/bank/" + bank.bank_id, d =>
            {
                list.Clear();
                list.Add(Fact("Bank id", bank.bank_id)); list.Add(Fact("Size index", F(bank.size)));
                list.Add(Fact("Screening quality", F(bank.screening_quality)));
                list.Add(Fact("ISO 20022 native", bank.iso20022_native == "1" ? "yes" : "no (MT)"));
                var h = L($"ACCOUNTS ({d.accounts.Length}) - click one", 13, new Color(1f, 0.6f, 0.15f), true); h.style.marginTop = 10; h.style.marginBottom = 4; list.Add(h);
                foreach (var a in d.accounts)
                {
                    var acc = a;
                    list.Add(Btn($"{acc.account_id}   -   {acc.segment}   -   income {F(acc.monthly_income, "0")}/mo", () => OpenAccount(pin, bank, acc)));
                }
            }, err => { list.Clear(); list.Add(L("ENGINE ERROR: " + err, 13, Color.red)); }));
        }

        void OpenAccount(CountryPin pin, BankRow bank, AccountRow acc)
        {
            trail.Add(new Crumb { label = Short(acc.account_id), show = () => OpenAccount(pin, bank, acc) }); RenderBar();
            Header("Account " + Short(acc.account_id), "ACCOUNT - a customer's account. KYC (know your customer) sets what activity is expected; transactions that depart from it are what monitoring looks for.");
            list.Add(L("Loading transactions...", 13));
            SetStatus("Account " + acc.account_id);
            StartCoroutine(api.Get<AccountDto>("/game/account/" + acc.account_id, d =>
            {
                list.Clear();
                var k = d.kyc;
                if (k != null)
                {
                    list.Add(Fact("Customer", $"{k.customer_id} ({k.party_type}, {k.occupation})"));
                    list.Add(Fact("Source of funds", k.source_of_funds)); list.Add(Fact("Expected monthly turnover", F(k.expected_monthly_turnover, "0")));
                    list.Add(Fact("Channel", k.channel)); list.Add(Fact("PEP", k.pep == "1" ? "YES" : "no"));
                    list.Add(Fact("Risk rating / CDD", k.risk_rating + " / " + k.cdd_level));
                }
                var h = L($"TRANSACTIONS ({d.transactions.Length}) - click one", 13, new Color(1f, 0.6f, 0.15f), true); h.style.marginTop = 10; h.style.marginBottom = 4; list.Add(h);
                foreach (var t in d.transactions)
                {
                    var tx = t;
                    bool illicit = tx.label == "1";
                    bool inbound = tx.dst_account == acc.account_id && tx.src_account != acc.account_id;
                    string dir = inbound ? "IN " : "OUT";
                    string mark = illicit ? "[!] " : "";
                    var b = Btn($"{mark}{tx.ts.Substring(0, 10)}  {dir}  {F(tx.amount, "0.00")} {tx.currency}  {tx.payment_format}  {tx.src_country}->{tx.dst_country}",
                        () => OpenTxn(pin, bank, acc, tx),
                        illicit ? new Color(0.35f, 0.1f, 0.12f) : (Color?)null, illicit ? new Color(1f, 0.85f, 0.85f) : (Color?)null);
                    list.Add(b);
                }
            }, err => { list.Clear(); list.Add(L("ENGINE ERROR: " + err, 13, Color.red)); }));
        }

        static string Short(string id) { return id.Length > 8 ? "..." + id.Substring(id.Length - 8) : id; }

        void OpenTxn(CountryPin pin, BankRow bank, AccountRow acc, TxnRow tx)
        {
            trail.Add(new Crumb { label = tx.txn_id, show = () => OpenTxn(pin, bank, acc, tx) }); RenderBar();
            Header("Transaction " + tx.txn_id, "TRANSACTION - money moving over a payment rail. The rail decides the message format; for crime, the scheme shows the pattern this transaction belongs to and its red flags.");
            list.Add(L("Loading detail...", 13));
            SetStatus("Transaction " + tx.txn_id);
            StartCoroutine(api.Get<TxnDto>("/game/txn/" + tx.txn_id, d =>
            {
                list.Clear();
                var t = d.txn;
                list.Add(Fact("When", t.ts)); list.Add(Fact("Amount", F(t.amount, "0.00") + " " + t.currency));
                list.Add(Fact("From", t.src_account + " (" + t.src_country + ")")); list.Add(Fact("To", t.dst_account + " (" + t.dst_country + ")"));
                list.Add(Fact("Payment format", t.payment_format));
                var s = d.scheme;
                if (s != null && !string.IsNullOrEmpty(s.scheme_id))
                {
                    bool bad = s.kind != "benign_lookalike";
                    Section("SCHEME - " + s.scheme_id + " (" + s.kind + ")");
                    list.Add(Fact("Size", s.n_txns + " transactions, total " + s.total_amount.ToString("0.00")));
                    list.Add(Fact("Window", s.start + " to " + s.end));
                    if (s.red_flags != null && s.red_flags.Length > 0)
                        foreach (var rf in s.red_flags) list.Add(L("RED FLAG: " + rf.Replace('_', ' '), 14, new Color(1f, 0.45f, 0.4f), true));
                    else list.Add(L(bad ? "No red flags recorded." : "A benign look-alike: it resembles a crime pattern but is legitimate. Good monitoring must not flag it.", 13, new Color(0.7f, 0.9f, 0.7f)));
                }
                else { Section("SCHEME"); list.Add(L("Not part of any scheme: ordinary activity.", 13)); }
                if (d.rail != null && !string.IsNullOrEmpty(d.rail.rail))
                {
                    var r = d.rail;
                    Section("PAYMENT RAIL");
                    list.Add(Fact("Rail / scheme", r.rail + " / " + r.scheme));
                    list.Add(Fact("Instructed amount", r.instructed_amount + " " + r.currency + "  (FX " + r.fx_eur_per_unit + " EUR/unit)"));
                    list.Add(Fact("Charge bearer", r.charge_bearer)); list.Add(Fact("UETR", r.uetr));
                    if (!string.IsNullOrEmpty(r.correspondent_chain)) list.Add(Fact("Correspondent chain", r.correspondent_chain.Replace(">", " > ")));
                }
                else { Section("PAYMENT RAIL"); list.Add(L("No rail recorded: this " + t.payment_format + " transaction is not an interbank message (twin release gap).", 13)); }
                if (d.messages != null && d.messages.Length > 0)
                {
                    foreach (var m in d.messages)
                    {
                        Section($"MESSAGE - {m.type} ({m.format}), hop {m.hop}: {m.sender_bic} to {m.receiver_bic}");
                        var body = L((m.body ?? "").Replace("><", ">\n<"), 11, new Color(0.7f, 1f, 0.8f));
                        body.style.backgroundColor = new Color(0f, 0f, 0f, 0.45f); body.style.paddingLeft = body.style.paddingRight = 8; body.style.paddingTop = body.style.paddingBottom = 6;
                        body.selection.isSelectable = true;
                        list.Add(body);
                    }
                }
                else { Section("MESSAGES"); list.Add(L("No interbank message recorded for this transaction (messages exist for a small subset in this release).", 13)); }
            }, err => { list.Clear(); list.Add(L("ENGINE ERROR: " + err, 13, Color.red)); }));
        }

        void Section(string t)
        {
            var h = L(t, 13, new Color(1f, 0.6f, 0.15f), true); h.style.marginTop = 10; h.style.marginBottom = 3; list.Add(h);
        }

        // ---------------------------------------------------------------- scripted tour (verification only: FINTWIN_TOUR=ISO/BANKID/ACCOUNTID/TXNID, FINTWIN_SHOTS=dir)
        IEnumerator Tour(string spec)
        {
            var p = spec.Split('/');
            string dir = Environment.GetEnvironmentVariable("FINTWIN_SHOTS") ?? Path.Combine(Application.dataPath, "..", "..", "..", "shots");
            Directory.CreateDirectory(dir);
            yield return new WaitForSeconds(1.5f);
            Shot(Path.Combine(dir, "1_globe.png")); yield return new WaitForSeconds(0.8f);
            CountryPin pin = null; foreach (var c in world.countries) if (c.iso2 == p[0]) pin = c;
            if (pin == null) yield break;
            OpenCountry(pin, true); yield return new WaitForSeconds(3f);
            Shot(Path.Combine(dir, "2_country.png")); yield return new WaitForSeconds(0.8f);
            CountryDto cd = null; yield return api.Get<CountryDto>("/game/country/" + pin.iso2, d => cd = d, e => Debug.LogError(e));
            BankRow bank = null; foreach (var b in cd.banks) if (b.bank_id == p[1]) bank = b;
            OpenBank(pin, bank); yield return new WaitForSeconds(1.5f);
            Shot(Path.Combine(dir, "3_bank.png")); yield return new WaitForSeconds(0.8f);
            BankDto bd = null; yield return api.Get<BankDto>("/game/bank/" + bank.bank_id, d => bd = d, e => Debug.LogError(e));
            AccountRow acc = null; foreach (var a in bd.accounts) if (a.account_id == p[2]) acc = a;
            OpenAccount(pin, bank, acc); yield return new WaitForSeconds(1.5f);
            Shot(Path.Combine(dir, "4_account.png")); yield return new WaitForSeconds(0.8f);
            AccountDto ad = null; yield return api.Get<AccountDto>("/game/account/" + acc.account_id, d => ad = d, e => Debug.LogError(e));
            TxnRow tx = null; foreach (var t in ad.transactions) if (t.txn_id == p[3]) tx = t;
            OpenTxn(pin, bank, acc, tx); yield return new WaitForSeconds(1.5f);
            Shot(Path.Combine(dir, "5_txn.png")); yield return new WaitForSeconds(0.8f);
            Debug.Log("FINTWIN_TOUR_DONE " + dir);
        }

        void Shot(string path) { ScreenCapture.CaptureScreenshot(path); Debug.Log("FINTWIN_SHOT " + path); }
    }
}
