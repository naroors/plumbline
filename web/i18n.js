// Plumbline page text in English (default) and Polish. Loaded before body.js and app.js.
// Missing keys fall back to English. To add a language: a block in STRINGS, a block in UNITS,
// its country in plumbline/i18n.py COUNTRY_LANG, and an `i18n:` block per check in exercises/*.yaml.
(() => {
  const STRINGS = {
    en: {
      "doc.title": "Plumbline: lift video analysis",
      "brand.tagline": "Form, measured",
      "counter.title": "Sets analyzed on this computer",
      "settings.open": "Settings",
      "chips.aria": "Filter recent sets",
      "chip.all": "All", "chip.bad": "Needs a fix", "chip.good": "Solid",
      "soon": "Coming soon",
      "list.aria": "Recent sets",
      "list.none_match": "No sets match this filter",
      "list.empty": "No sets yet\nYour analyzed sets appear here",
      "list.fix": "fix", "list.pass": "pass", "list.retake": "retake",
      "list.solid": "Solid set", "list.not_judged": "Not judged",

      "analyze.h": "[analyze]",
      "lead": "Film one set and upload it. Plumbline measures every rep and tells you the one thing to fix on your next set.",
      "lead.film": "How to film",
      "area.help": "Someone else in the video? Pick the half you're in.",
      "submit.hint": "Choose a video first.",
      "drop.title": "Drop your video here",
      "drop.sub": "or click to choose · MP4, MOV or WebM · up to 300 MB",
      "drop.change": "Change",
      "row.lift": "Lift", "row.area": "Area", "row.words": "AI text",
      "lift.view": "{name} · {view} view", "view.side": "side", "view.front": "front", "view.angled": "45°", "view.front_or_45": "front or 45°",
      "res.view": "Camera angle found in the video: {view}.",
      "res.view_front": "End-on, a lockout where the elbows bend towards your feet can be missed.",
      "res.view_angled": "From 45° elbow flare and a tilting bar can't be measured: film from the foot end to check them too.",
      "res.view_side": "Side-on can't show elbow flare, grip width or a tilting bar. Next time film from the foot end or at 45°.",
      "area.aria": "Part of the video", "area.full": "Whole", "area.left": "Left ½", "area.right": "Right ½",
      "words.default": "AI rewords the findings. Rules decide.",
      "words.on": "On ·", "words.off": "Off · no API key",
      "words.change": "Change", "words.add_key": "Add key", "words.model": "Model",
      "submit": "Analyze my form", "uploading": "Uploading", "upload_failed": "Upload failed",

      "step.1": "Tracking your body", "step.2": "Measuring angles and reps", "step.3": "Checking your form", "step.4": "Drawing your video",
      "prog.title": "Analyzing your set", "prog.local": "Runs on this computer", "prog.waiting": "Waiting for another set to finish",
      "prog.failed": "Analysis failed", "prog.went_wrong": "Something went wrong: {err}", "prog.not_found": "This analysis wasn't found",
      "prog.back": "Try another video", "prog.your_set": "Your set",

      "film.h": "[how to film]",
      "film.1": "Side-on, camera at 90°", "film.2": "Whole body in frame", "film.3": "Phone low, about hip height",
      "film.4": "Nothing covering your legs", "film.5": "Three or more reps",
      "how.h": "[how it works]",
      "how.p": "Your joints are tracked frame by frame on this computer. Rules measure every rep and decide what is wrong; the AI only puts it into words. Your video never leaves the machine.",

      "back": "<- Back",
      "set.title": "Settings",
      "set.lang_h": "[language]",
      "set.key_h": "[openrouter api key]",
      "set.key_help": "Used only to word the feedback. Get one at openrouter.ai/keys. It is saved on this computer in settings.json and is never shown again in full.",
      "set.no_key": "No key set", "set.key_env": "Using the key from .env · ends in {hint}", "set.key_saved": "Key saved · ends in {hint}",
      "set.key_aria": "New OpenRouter API key", "set.key_replace": "Paste a new key to replace it", "set.key_remove": "Remove key",
      "set.models_h": "[models]",
      "set.models_help": "Any OpenRouter model ID, like openai/gpt-4o-mini or anthropic/claude-sonnet-4.5. The selected one words your feedback.",
      "set.model_aria": "Model", "set.default": "default", "set.remove": "Remove", "set.remove_aria": "Remove {m}",
      "set.model_ph": "provider/model-name", "set.model_add_aria": "Model ID to add", "set.add": "Add",
      "set.saved": "Saved. Applies to your next set.", "set.key_removed": "Key removed.", "set.save": "Save settings",
      "set.bad_model": "Model IDs look like provider/model-name, with no spaces.",
      "set.load_failed": "Couldn't load settings. Is the server running?", "set.save_failed": "Couldn't save ({status}).",

      "res.video_dl": "Video ↓", "res.report_dl": "Report ↓", "res.speed": "Speed",
      "res.measured": "{exercise} · {n} {unit} measured",
      "res.unjudged": "Couldn't judge this set",
      "res.unjudged_cue": "Follow the filming tips for this lift: the whole movement in frame and nothing in the way.",
      "res.solid": "Solid set",
      "res.solid_cue": "Every measured check passed. Keep it consistent and add weight gradually.",
      "res.fix_h": "[your one fix]", "res.next_h": "[next set]", "res.again_h": "[film it again]",
      "res.notes_h": "[coach notes]", "res.ai": "· ai-worded", "res.template": "· template", "res.template_why": "· template ({why})",
      "res.older_lang": "This set's AI notes were written in another language and stay in that language.",
      "res.checks_h": "[checks]",
      "chk.not_measured": "Not measured", "chk.fix": "Fix · {unit} {ids}", "chk.pass": "Pass · {n}/{n}",
      "chk.top": "at the top", "chk.bottom": "at the bottom", "chk.range": "{min} to {max}",
      "res.person_pct": "A person was only found in {pct}% of frames",
      "res.hard_cuts": "Detected {n} hard cuts: this looks like an edited video, not one continuous set.",
      "tbl.reps_h": "[rep by rep]", "tbl.reps_note": "· angles at the bottom, lockout at the top",
      "tbl.parts_h": "[what it measured]", "tbl.parts_note": "· no clear reps, each part judged at its deepest point",
      "tbl.rep": "Rep", "tbl.down": "Down", "tbl.up": "Up", "tbl.hinge": "Hinge", "tbl.knee": "Knee", "tbl.shin": "Shin",
      "tbl.lockout": "Lockout", "tbl.result": "Result", "tbl.part": "Part", "tbl.time": "Time",
      "tbl.not_judged": "Not judged", "tbl.good": "Good",
      "res.fine": "Measurements from a single phone camera are estimates, not medical advice. Stop if something hurts.",

      "why.no_key": "no API key set", "why.rejected": "API key was rejected", "why.no_credits": "no credits left on the key",
      "why.model_not_found": "model wasn't found", "why.rate_limited": "rate limited", "why.empty": "the model returned an empty answer",
      "why.unreachable": "couldn't reach OpenRouter", "why.error": "OpenRouter error {code}",

      "tag.hip": "Hip", "tag.knee": "Knee", "tag.torso": "Torso", "tag.from_plumb": "from plumb",
      "aria.home": "Plumbline home", "aria.lang": "Language", "aria.results": "Results",
      "worst.h": "[worst rep]", "worst.play": "Show in the video",
      "worst.cap": "Rep {n} at the bottom · {fails}",
      "row.play": "Show this rep in the video",
      "film.fig_aria": "Phone at hip height, side-on to the lifter, whole body in frame",
      "film.fig_dist": "2–4 m", "film.fig_angle": "90°", "film.fig_hip": "hip height",
      "drift.h": "[drift vs your best rep]", "drift.note": "· reference: rep {n}, the deepest of the first three",
      "drift.depth": "Hinge depth", "drift.depth_u": "· torso lean at the bottom, higher is deeper",
      "drift.tempo": "Lowering time", "drift.tempo_u": "· seconds from top to bottom",
      "drift.ref": "best rep {n}", "drift.flagged": "drifted",
      "drift.tip_depth": "Rep {n} · {v}{u} · {d}{u} vs best",
      "drift.note_fast": "· reference: rep {n}, the fastest of the first three",
      "drift.tempo_lowering": "Lowering time", "drift.tempo_lowering_u": "· seconds from top to bottom",
      "drift.tempo_rising": "Lifting time", "drift.tempo_rising_u": "· seconds for the lifting half of each rep",
      "tbl.cols_note": "· measured at the bottom, lockout at the top",
      "coach.h": "[ask the coach]", "coach.note": "· works from this set's measurements, not the video itself",
      "coach.q_weak": "What are my weak points in this set?", "coach.q_why": "Why is this happening?",
      "coach.q_mobility": "Could mobility be the cause? How do I check?", "coach.q_plan": "Make me a plan to fix it",
      "coach.placeholder": "Ask about this set, your goals, or a plan…", "coach.aria": "Message to the coach",
      "coach.send": "Send", "coach.you": "You", "coach.coach": "Coach", "coach.thinking": "Thinking…",
      "coach.off": "The coach chat needs an OpenRouter API key.", "coach.add_key": "Add a key in Settings",
      "coach.clear": "Clear chat", "coach.clear_q": "Delete this chat? This can't be undone.",
      "coach.model": "model: {model} · your messages and the set's numbers are sent to OpenRouter",
      "coach.cut": "The answer was cut short. Ask \"continue\" for the rest.",
      "coach.failed": "The coach couldn't answer: {why}.", "coach.err_busy": "Still answering your last question.",
      "coach.err_too_long": "That message is too long (2000 characters max).",
      "res.untuned": "New lift: its limits are first guesses, not yet checked against real clips. Treat the verdict as a rough guide.", "drift.tip_tempo": "Rep {n} · {v}s · {d}% vs best",
      "drift.aria_depth": "Hinge depth per rep", "drift.aria_tempo": "Lowering time per rep",
    },

    pl: {
      "doc.title": "Plumbline: analiza nagrania ćwiczenia",
      "brand.tagline": "Technika w liczbach",
      "counter.title": "Serie przeanalizowane na tym komputerze",
      "settings.open": "Ustawienia",
      "chips.aria": "Filtruj ostatnie serie",
      "chip.all": "Wszystkie", "chip.bad": "Do poprawy", "chip.good": "Dobre",
      "soon": "Wkrótce",
      "list.aria": "Ostatnie serie",
      "list.none_match": "Żadna seria nie pasuje do filtra",
      "list.empty": "Brak serii\nTu pojawią się przeanalizowane serie",
      "list.fix": "popraw", "list.pass": "ok", "list.retake": "nagraj ponownie",
      "list.solid": "Dobra seria", "list.not_judged": "Nie oceniono",

      "analyze.h": "[analiza]",
      "lead": "Nagraj jedną serię i wgraj ją. Plumbline mierzy każde powtórzenie i mówi, co jedno poprawić w następnej serii.",
      "lead.film": "Jak nagrywać",
      "area.help": "Ktoś jeszcze jest na nagraniu? Wybierz połowę, na której jesteś.",
      "submit.hint": "Najpierw wybierz nagranie.",
      "drop.title": "Upuść tu nagranie",
      "drop.sub": "lub kliknij, aby wybrać · MP4, MOV lub WebM · do 300 MB",
      "drop.change": "Zmień",
      "row.lift": "Ćwiczenie", "row.area": "Kadr", "row.words": "Opis AI",
      "lift.view": "{name} · widok {view}", "view.side": "z boku", "view.front": "z przodu", "view.angled": "pod kątem 45°", "view.front_or_45": "z przodu lub pod kątem 45°",
      "res.view": "Kąt kamery wykryty w nagraniu: {view}.",
      "res.view_front": "Patrząc od strony nóg, wyprost z łokciami zgiętymi w stronę stóp może zostać przeoczony.",
      "res.view_angled": "Pod kątem 45° nie da się zmierzyć łokci uciekających na boki ani przechyłu sztangi: nagraj od strony nóg, żeby je też sprawdzić.",
      "res.view_side": "Z boku nie widać łokci na boki, szerokości chwytu ani przechyłu sztangi. Następnym razem nagraj od strony nóg albo pod kątem 45°.",
      "area.aria": "Część nagrania", "area.full": "Całość", "area.left": "Lewa ½", "area.right": "Prawa ½",
      "words.default": "AI tylko opisuje wyniki. Decydują reguły.",
      "words.on": "Wł. ·", "words.off": "Wył. · brak klucza API",
      "words.change": "Zmień", "words.add_key": "Dodaj klucz", "words.model": "Model",
      "submit": "Analizuj technikę", "uploading": "Wysyłanie", "upload_failed": "Wysyłanie nie powiodło się",

      "step.1": "Śledzenie ciała", "step.2": "Pomiar kątów i powtórzeń", "step.3": "Ocena techniki", "step.4": "Rysowanie nagrania",
      "prog.title": "Analiza serii", "prog.local": "Działa na tym komputerze", "prog.waiting": "Czekam, aż skończy się inna seria",
      "prog.failed": "Analiza nie powiodła się", "prog.went_wrong": "Coś poszło nie tak: {err}", "prog.not_found": "Nie znaleziono tej analizy",
      "prog.back": "Spróbuj innego nagrania", "prog.your_set": "Twoja seria",

      "film.h": "[jak nagrywać]",
      "film.1": "Z boku, kamera pod kątem 90°", "film.2": "Całe ciało w kadrze", "film.3": "Telefon nisko, na wysokości bioder",
      "film.4": "Nic nie zasłania nóg", "film.5": "Trzy lub więcej powtórzeń",
      "how.h": "[jak to działa]",
      "how.p": "Twoje stawy są śledzone klatka po klatce na tym komputerze. Reguły mierzą każde powtórzenie i decydują, co jest nie tak; AI tylko ubiera to w słowa. Twoje nagranie nigdy nie opuszcza komputera.",

      "back": "<- Wróć",
      "set.title": "Ustawienia",
      "set.lang_h": "[język]",
      "set.key_h": "[klucz api openrouter]",
      "set.key_help": "Służy tylko do sformułowania opisu. Klucz zdobędziesz na openrouter.ai/keys. Jest zapisany na tym komputerze w settings.json i nigdy nie jest ponownie pokazywany w całości.",
      "set.no_key": "Brak klucza", "set.key_env": "Używany klucz z .env · kończy się na {hint}", "set.key_saved": "Klucz zapisany · kończy się na {hint}",
      "set.key_aria": "Nowy klucz API OpenRouter", "set.key_replace": "Wklej nowy klucz, aby go zastąpić", "set.key_remove": "Usuń klucz",
      "set.models_h": "[modele]",
      "set.models_help": "Dowolny identyfikator modelu OpenRouter, np. openai/gpt-4o-mini lub anthropic/claude-sonnet-4.5. Wybrany model formułuje opis.",
      "set.model_aria": "Model", "set.default": "domyślny", "set.remove": "Usuń", "set.remove_aria": "Usuń {m}",
      "set.model_ph": "dostawca/nazwa-modelu", "set.model_add_aria": "Identyfikator modelu do dodania", "set.add": "Dodaj",
      "set.saved": "Zapisano. Obowiązuje od następnej serii.", "set.key_removed": "Klucz usunięty.", "set.save": "Zapisz ustawienia",
      "set.bad_model": "Identyfikator modelu wygląda tak: dostawca/nazwa-modelu, bez spacji.",
      "set.load_failed": "Nie udało się wczytać ustawień. Czy serwer działa?", "set.save_failed": "Nie udało się zapisać ({status}).",

      "res.video_dl": "Nagranie ↓", "res.report_dl": "Raport ↓", "res.speed": "Prędkość",
      "res.measured": "{exercise} · zmierzono: {n} {unit}",
      "res.unjudged": "Nie da się ocenić tej serii",
      "res.unjudged_cue": "Nagraj zgodnie ze wskazówkami dla tego ćwiczenia: cały ruch w kadrze i nic nie zasłania.",
      "res.solid": "Dobra seria",
      "res.solid_cue": "Wszystkie mierzone elementy zaliczone. Utrzymaj powtarzalność i stopniowo dokładaj ciężaru.",
      "res.fix_h": "[jedna rzecz do poprawy]", "res.next_h": "[następna seria]", "res.again_h": "[nagraj ponownie]",
      "res.notes_h": "[uwagi trenera]", "res.ai": "· opis ai", "res.template": "· szablon", "res.template_why": "· szablon ({why})",
      "res.older_lang": "Opis AI tej serii powstał w innym języku i zostaje w tamtym języku.",
      "res.checks_h": "[sprawdzane elementy]",
      "chk.not_measured": "Nie zmierzono", "chk.fix": "Popraw · {unit} {ids}", "chk.pass": "Zaliczone · {n}/{n}",
      "chk.top": "na górze", "chk.bottom": "na dole", "chk.range": "od {min} do {max}",
      "res.person_pct": "Osobę wykryto tylko w {pct}% klatek",
      "res.hard_cuts": "Wykryto cięcia ({n}): to wygląda na zmontowane nagranie, a nie jedną ciągłą serię.",
      "tbl.reps_h": "[powtórzenie po powtórzeniu]", "tbl.reps_note": "· kąty na dole, wyprost na górze",
      "tbl.parts_h": "[co zmierzono]", "tbl.parts_note": "· brak wyraźnych powtórzeń, każdą część oceniono w najgłębszym punkcie",
      "tbl.rep": "Powt.", "tbl.down": "W dół", "tbl.up": "W górę", "tbl.hinge": "Zgięcie", "tbl.knee": "Kolano", "tbl.shin": "Piszczel",
      "tbl.lockout": "Wyprost", "tbl.result": "Wynik", "tbl.part": "Część", "tbl.time": "Czas",
      "tbl.not_judged": "Nie oceniono", "tbl.good": "Dobrze",
      "res.fine": "Pomiary z jednej kamery telefonu są szacunkowe i nie są poradą medyczną. Przerwij, jeśli coś boli.",

      "why.no_key": "brak klucza API", "why.rejected": "klucz API został odrzucony", "why.no_credits": "brak środków na kluczu",
      "why.model_not_found": "nie znaleziono modelu", "why.rate_limited": "przekroczony limit zapytań", "why.empty": "model zwrócił pustą odpowiedź",
      "why.unreachable": "brak połączenia z OpenRouter", "why.error": "błąd OpenRouter {code}",

      "tag.hip": "Biodro", "tag.knee": "Kolano", "tag.torso": "Tułów", "tag.from_plumb": "od pionu",
      "aria.home": "Plumbline, strona główna", "aria.lang": "Język", "aria.results": "Wyniki",
      "worst.h": "[najgorsze powtórzenie]", "worst.play": "Pokaż na nagraniu",
      "worst.cap": "Powtórzenie {n} na dole · {fails}",
      "row.play": "Pokaż to powtórzenie na nagraniu",
      "film.fig_aria": "Telefon na wysokości bioder, z boku ćwiczącego, całe ciało w kadrze",
      "film.fig_dist": "2–4 m", "film.fig_angle": "90°", "film.fig_hip": "biodra",
      "drift.h": "[odchylenie od najlepszego powtórzenia]", "drift.note": "· wzorzec: powtórzenie {n}, najgłębsze z pierwszych trzech",
      "drift.depth": "Głębokość zgięcia", "drift.depth_u": "· pochylenie tułowia na dole, wyżej znaczy głębiej",
      "drift.tempo": "Czas opuszczania", "drift.tempo_u": "· sekundy od góry do dołu",
      "drift.ref": "najlepsze: {n}", "drift.flagged": "odchylenie",
      "drift.tip_depth": "Powt. {n} · {v}{u} · {d}{u} wobec najlepszego",
      "drift.note_fast": "· wzorzec: powtórzenie {n}, najszybsze z pierwszych trzech",
      "drift.tempo_lowering": "Czas opuszczania", "drift.tempo_lowering_u": "· sekundy od góry do dołu",
      "drift.tempo_rising": "Czas podnoszenia", "drift.tempo_rising_u": "· sekundy na fazę podnoszenia w każdym powtórzeniu",
      "tbl.cols_note": "· pomiar na dole, wyprost na górze",
      "coach.h": "[zapytaj trenera]", "coach.note": "· opiera się na pomiarach z tej serii, nie na samym nagraniu",
      "coach.q_weak": "Jakie są moje słabe punkty w tej serii?", "coach.q_why": "Dlaczego tak się dzieje?",
      "coach.q_mobility": "Czy przyczyną może być mobilność? Jak to sprawdzić?", "coach.q_plan": "Ułóż mi plan, żeby to poprawić",
      "coach.placeholder": "Zapytaj o tę serię, swoje cele albo plan…", "coach.aria": "Wiadomość do trenera",
      "coach.send": "Wyślij", "coach.you": "Ty", "coach.coach": "Trener", "coach.thinking": "Myślę…",
      "coach.off": "Czat z trenerem wymaga klucza API OpenRouter.", "coach.add_key": "Dodaj klucz w Ustawieniach",
      "coach.clear": "Wyczyść czat", "coach.clear_q": "Usunąć ten czat? Nie da się tego cofnąć.",
      "coach.model": "model: {model} · twoje wiadomości i liczby z serii trafiają do OpenRouter",
      "coach.cut": "Odpowiedź została ucięta. Napisz „dalej”, żeby dostać resztę.",
      "coach.failed": "Trener nie mógł odpowiedzieć: {why}.", "coach.err_busy": "Trener wciąż odpowiada na poprzednie pytanie.",
      "coach.err_too_long": "Ta wiadomość jest za długa (maks. 2000 znaków).",
      "res.untuned": "Nowe ćwiczenie: progi to wstępne założenia, jeszcze niesprawdzone na prawdziwych nagraniach. Traktuj ocenę orientacyjnie.", "drift.tip_tempo": "Powt. {n} · {v}s · {d}% wobec najlepszego",
      "drift.aria_depth": "Głębokość zgięcia w każdym powtórzeniu", "drift.aria_tempo": "Czas opuszczania w każdym powtórzeniu",
    },
  };

  // Units of a set, by plural category (Intl.PluralRules: one / few / many / other).
  const UNITS = {
    en: { set: { one: "set", other: "sets" }, rep: { one: "rep", other: "reps" }, segment: { one: "segment", other: "segments" }, clip: { one: "clip", other: "clips" } },
    pl: { set: { one: "seria", few: "serie", many: "serii", other: "serii" }, rep: { one: "powtórzenie", few: "powtórzenia", many: "powtórzeń", other: "powtórzenia" },
          segment: { one: "część", few: "części", many: "części", other: "części" },
          clip: { one: "klip", few: "klipy", many: "klipów", other: "klipy" } },
  };

  // The language question, shown in the suggested language and in English, since the
  // person may be travelling or on a VPN and not read the suggested language at all.
  const ASK = {
    pl: { country: "Poland", q: "Wygląda na to, że łączysz się z Polski. Czy jesteś z Polski?", yes: "Tak, po polsku",
          later: "Możesz to zmienić w Ustawieniach." },
  };
  const NAMES = { en: "English", pl: "Polski" };
  const LANGS = Object.keys(STRINGS);
  const KEY = "plumbline.lang", ASKED = "plumbline.langAsked";

  const store = { get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
                  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } } };
  let lang = LANGS.includes(store.get(KEY)) ? store.get(KEY) : "en";

  function t(key, vars) {
    const s = STRINGS[lang][key] ?? STRINGS.en[key] ?? key;
    return vars ? s.replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m)) : s;
  }
  function unit(name, n) {
    const forms = UNITS[lang][name] || UNITS.en[name];
    if (!forms) return name;
    const cat = new Intl.PluralRules(lang).select(n);
    return forms[cat] || forms.other;
  }

  // Before a list of numbers ("reps 1, 2, 5"), Polish uses the nominative plural whatever the count.
  function unitList(name, n) { return unit(name, n === 1 ? 1 : 2); }

  // Elements say what they need: data-i18n (text), data-i18n-ph (placeholder),
  // data-i18n-aria (aria-label), data-i18n-title (title).
  function applyStatic(root = document) {
    document.documentElement.lang = lang;
    document.title = t("doc.title");
    root.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
    root.querySelectorAll("[data-i18n-ph]").forEach((el) => { el.placeholder = t(el.dataset.i18nPh); });
    root.querySelectorAll("[data-i18n-aria]").forEach((el) => { el.setAttribute("aria-label", t(el.dataset.i18nAria)); });
    root.querySelectorAll("[data-i18n-title]").forEach((el) => { el.title = t(el.dataset.i18nTitle); });
    root.querySelectorAll("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  }

  function setLang(next, { remember = true } = {}) {
    if (!LANGS.includes(next)) return;
    if (remember) { store.set(KEY, next); store.set(ASKED, "1"); document.querySelector(".lang-ask")?.remove(); }
    if (next === lang) return;
    lang = next;
    applyStatic();
    dispatchEvent(new CustomEvent("langchange", { detail: { lang } }));
  }

  // ---- first visit: suggest a language from the country, but ask before switching ----
  function decide(country, suggested) {
    // Returns the language to ask about, or null. Never switches by itself.
    if (store.get(ASKED) || store.get(KEY)) return null;
    if (!suggested || suggested === "en" || !LANGS.includes(suggested) || !ASK[suggested]) return null;
    return suggested;
  }
  function ask(target) {
    const a = ASK[target];
    const box = document.createElement("div");
    box.className = "lang-ask"; box.setAttribute("role", "dialog"); box.setAttribute("aria-labelledby", "lang-ask-q");
    box.lang = target;
    box.innerHTML = `
      <p id="lang-ask-q" class="lang-q"></p>
      <p class="lang-q-en" lang="en"></p>
      <div class="lang-btns">
        <button type="button" class="lang-yes"></button>
        <button type="button" class="link lang-no" lang="en">No, keep English</button>
      </div>
      <p class="lang-later"></p>`;
    box.querySelector(".lang-q").textContent = a.q;
    box.querySelector(".lang-q-en").textContent = `It looks like you're connecting from ${a.country}. Are you from ${a.country}?`;
    box.querySelector(".lang-yes").textContent = a.yes;
    box.querySelector(".lang-later").textContent = `${a.later} · You can change this in Settings.`;
    const close = (choice) => { setLang(choice); box.remove(); };
    box.querySelector(".lang-yes").addEventListener("click", () => close(target));
    box.querySelector(".lang-no").addEventListener("click", () => close("en"));
    document.body.appendChild(box);
    box.querySelector(".lang-yes").focus();
  }
  async function detect(override) {
    let info = override;
    if (!info) {
      if (store.get(ASKED) || store.get(KEY)) return null;   // already chose: no lookup at all
      try { info = await fetch("/api/locale").then((r) => r.json()); } catch { return null; }
    }
    const target = decide(info.country, info.suggested);
    if (target) ask(target);
    return target;
  }

  window.I18N = { t, unit, unitList, setLang, applyStatic, detect, langs: LANGS, names: NAMES, get lang() { return lang; } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => applyStatic());
  else applyStatic();
})();
