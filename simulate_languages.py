"""
simulate_languages.py — device-free regression suite for lang_checker.py

Feeds realistic HMI screen text (28 languages incl. RTL, CJK, diacritic-heavy)
through the real detection/decision logic with OCR mocked. No ADB / PaddleOCR needed.
Run before every release:   python simulate_languages.py
Exit code 0 = all checks passed.
"""
import sys, types, random, unicodedata, io, contextlib, importlib
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image

def load_lc():
    for m in ("lang_checker", "config"):
        sys.modules.pop(m, None)
    dev = types.ModuleType("device")
    dev.crop_zone = lambda img: (img, (0, 0, 10, 10))
    dev.screenshot = lambda: Image.new("RGB", (10, 10))
    sys.modules["device"] = dev
    with contextlib.redirect_stdout(io.StringIO()):
        lc = importlib.import_module("lang_checker")
    lc.time.sleep = lambda s: None
    return lc

RTL = {"ar", "he", "fa"}
_TR = {"ł": "l", "Ł": "L", "ø": "o", "Ø": "O", "đ": "d", "Đ": "D", "ß": "ss", "æ": "ae", "å": "a", "Å": "A"}
def strip_diacritics(t):
    t = "".join(_TR.get(c, c) for c in t)
    return "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))

def build(lc, lines, rtl=False, rng=None, conf_lo=0.88, noise=False, w=1280):
    rng = rng or random.Random(1)
    if noise:
        lines = ["12:45", "21°C", "CUPRA"] + list(lines)
    words = []
    for i, t in enumerate(lines):
        t = lc._clean_ocr_text(t.strip())
        if not t: continue
        left = (w - 100 - 12 * len(t)) if rtl else 100
        words.append({"text": t, "confidence": round(rng.uniform(conf_lo, 0.99), 3),
                      "bbox": [[left, i*60], [left+10, i*60], [left+10, i*60+20], [left, i*60+20]],
                      "top": i * 60, "left": left,
                      "script": "latin" if lc._is_latin(t) else "native",
                      "universal": lc._is_universal_term(t)})
    return words

def run(lc, expected, lines, **kw):
    rtl = kw.pop("rtl", False)
    words = build(lc, lines, rtl=rtl, **kw)
    text = " ".join(w["text"] for w in words)
    lc.ocr_image = lambda img, iso, _t=text, _w=words: (_t, _w)
    lc.reset_detection_history()
    with contextlib.redirect_stdout(io.StringIO()):
        return lc._evaluate(Image.new("RGB", (1280, 720)), expected, expected)


# ── Test data ─────────────────────────────────────────────────────────────────
# Realistic HMI menu text per language. 3 screens each (settings / phone / navigation).
S = {}
S["en"] = [["Sound","Display","Language","Date and time","Connectivity","Vehicle settings","Driver assistance","Software update","Reset to factory settings"],
 ["Connect your smartphone via Bluetooth","Paired devices","Add new device","Android Auto","Wireless Apple CarPlay","Wi-Fi hotspot","Remove all devices"],
 ["Enter destination","Recent destinations","Route options","Avoid motorways","Avoid toll roads","Show traffic information","Show on map"]]
S["fr"] = [["Son","Affichage","Langue","Date et heure","Connectivité","Réglages du véhicule","Aide à la conduite","Mise à jour du logiciel","Rétablir les réglages d'usine"],
 ["Connectez votre smartphone via Bluetooth","Appareils associés","Ajouter un nouvel appareil","Android Auto","Apple CarPlay sans fil","Point d'accès Wi-Fi","Supprimer tous les appareils"],
 ["Saisir la destination","Dernières destinations","Options d'itinéraire","Éviter les autoroutes","Éviter les péages","Afficher les informations de trafic","Afficher sur la carte"]]
S["de"] = [["Klang","Anzeige","Sprache","Datum und Uhrzeit","Konnektivität","Fahrzeugeinstellungen","Fahrerassistenz","Software-Update","Auf Werkseinstellungen zurücksetzen"],
 ["Smartphone über Bluetooth verbinden","Gekoppelte Geräte","Neues Gerät hinzufügen","Android Auto","Kabelloses Apple CarPlay","WLAN-Hotspot","Alle Geräte entfernen"],
 ["Ziel eingeben","Letzte Ziele","Routenoptionen","Autobahnen vermeiden","Mautstraßen vermeiden","Verkehrsinformationen anzeigen","Auf der Karte anzeigen"]]
S["es"] = [["Sonido","Pantalla","Idioma","Fecha y hora","Conectividad","Ajustes del vehículo","Asistentes a la conducción","Actualización de software","Restablecer ajustes de fábrica"],
 ["Conecte su smartphone mediante Bluetooth","Dispositivos vinculados","Añadir nuevo dispositivo","Android Auto","Apple CarPlay inalámbrico","Punto de acceso Wi-Fi","Eliminar todos los dispositivos"],
 ["Introducir destino","Destinos recientes","Opciones de ruta","Evitar autopistas","Evitar peajes","Mostrar información de tráfico","Mostrar en el mapa"]]
S["it"] = [["Suono","Schermo","Lingua","Data e ora","Connettività","Impostazioni del veicolo","Assistenza alla guida","Aggiornamento software","Ripristina impostazioni di fabbrica"],
 ["Collega lo smartphone tramite Bluetooth","Dispositivi associati","Aggiungi nuovo dispositivo","Android Auto","Apple CarPlay wireless","Hotspot Wi-Fi","Rimuovi tutti i dispositivi"],
 ["Inserisci destinazione","Ultime destinazioni","Opzioni percorso","Evita autostrade","Evita strade a pedaggio","Mostra informazioni sul traffico","Mostra sulla mappa"]]
S["pt"] = [["Som","Ecrã","Idioma","Data e hora","Conectividade","Definições do veículo","Assistência à condução","Atualização de software","Repor definições de fábrica"],
 ["Ligue o seu smartphone através de Bluetooth","Dispositivos emparelhados","Adicionar novo dispositivo","Android Auto","Apple CarPlay sem fios","Ponto de acesso Wi-Fi","Remover todos os dispositivos"],
 ["Introduzir destino","Destinos recentes","Opções de rota","Evitar autoestradas","Evitar portagens","Mostrar informações de trânsito","Mostrar no mapa"]]
S["nl"] = [["Geluid","Scherm","Taal","Datum en tijd","Connectiviteit","Voertuiginstellingen","Rijhulpsystemen","Software-update","Fabrieksinstellingen herstellen"],
 ["Verbind uw smartphone via Bluetooth","Gekoppelde apparaten","Nieuw apparaat toevoegen","Android Auto","Draadloze Apple CarPlay","Wifi-hotspot","Alle apparaten verwijderen"],
 ["Bestemming invoeren","Recente bestemmingen","Routeopties","Snelwegen vermijden","Tolwegen vermijden","Verkeersinformatie weergeven","Op kaart tonen"]]
S["cs"] = [["Zvuk","Displej","Jazyk","Datum a čas","Připojení","Nastavení vozidla","Asistenční systémy řidiče","Aktualizace softwaru","Obnovit tovární nastavení"],
 ["Připojte svůj smartphone přes Bluetooth","Spárovaná zařízení","Přidat nové zařízení","Android Auto","Bezdrátové Apple CarPlay","Hotspot Wi-Fi","Odebrat všechna zařízení"],
 ["Zadat cíl","Poslední cíle","Možnosti trasy","Vyhnout se dálnicím","Vyhnout se placeným úsekům","Zobrazit dopravní informace","Zobrazit na mapě"]]
S["sk"] = [["Zvuk","Displej","Jazyk","Dátum a čas","Pripojenie","Nastavenia vozidla","Asistenčné systémy vodiča","Aktualizácia softvéru","Obnoviť továrenské nastavenia"],
 ["Pripojte svoj smartfón cez Bluetooth","Spárované zariadenia","Pridať nové zariadenie","Android Auto","Bezdrôtové Apple CarPlay","Hotspot Wi-Fi","Odstrániť všetky zariadenia"],
 ["Zadať cieľ","Posledné cieľové miesta","Možnosti trasy","Vyhnúť sa diaľniciam","Vyhnúť sa spoplatneným úsekom","Zobraziť dopravné informácie","Zobraziť na mape"]]
S["pl"] = [["Dźwięk","Wyświetlacz","Język","Data i godzina","Łączność","Ustawienia pojazdu","Systemy wspomagania kierowcy","Aktualizacja oprogramowania","Przywróć ustawienia fabryczne"],
 ["Połącz smartfon przez Bluetooth","Sparowane urządzenia","Dodaj nowe urządzenie","Android Auto","Bezprzewodowe Apple CarPlay","Hotspot Wi-Fi","Usuń wszystkie urządzenia"],
 ["Wprowadź cel podróży","Ostatnie cele","Opcje trasy","Unikaj autostrad","Unikaj dróg płatnych","Pokaż informacje o ruchu drogowym","Pokaż na mapie"]]
S["hu"] = [["Hang","Kijelző","Nyelv","Dátum és idő","Kapcsolatok","Jármű beállításai","Vezetéstámogató rendszerek","Szoftverfrissítés","Gyári beállítások visszaállítása"],
 ["Csatlakoztassa okostelefonját Bluetooth-on keresztül","Párosított eszközök","Új eszköz hozzáadása","Android Auto","Vezeték nélküli Apple CarPlay","Wi-Fi hotspot","Minden eszköz eltávolítása"],
 ["Úti cél megadása","Legutóbbi úti célok","Útvonal-beállítások","Autópályák elkerülése","Fizetős utak elkerülése","Forgalmi információk megjelenítése","Megjelenítés a térképen"]]
S["ro"] = [["Sunet","Afișaj","Limbă","Data și ora","Conectivitate","Setările vehiculului","Asistență pentru șofer","Actualizare software","Resetare la setările din fabrică"],
 ["Conectați smartphone-ul prin Bluetooth","Dispozitive asociate","Adăugați un dispozitiv nou","Android Auto","Apple CarPlay fără fir","Hotspot Wi-Fi","Eliminați toate dispozitivele"],
 ["Introduceți destinația","Destinații recente","Opțiuni de rută","Evitați autostrăzile","Evitați drumurile cu taxă","Afișați informații despre trafic","Afișați pe hartă"]]
S["tr"] = [["Ses","Ekran","Dil","Tarih ve saat","Bağlantı","Araç ayarları","Sürücü destek sistemleri","Yazılım güncellemesi","Fabrika ayarlarına sıfırla"],
 ["Akıllı telefonunuzu Bluetooth ile bağlayın","Eşleştirilmiş cihazlar","Yeni cihaz ekle","Android Auto","Kablosuz Apple CarPlay","Wi-Fi erişim noktası","Tüm cihazları kaldır"],
 ["Hedef gir","Son hedefler","Rota seçenekleri","Otoyollardan kaçın","Ücretli yollardan kaçın","Trafik bilgilerini göster","Haritada göster"]]
S["sv"] = [["Ljud","Skärm","Språk","Datum och tid","Anslutning","Fordonsinställningar","Förarassistans","Programvaruuppdatering","Återställ till fabriksinställningar"],
 ["Anslut din smartphone via Bluetooth","Parkopplade enheter","Lägg till ny enhet","Android Auto","Trådlös Apple CarPlay","Wi-Fi-surfzon","Ta bort alla enheter"],
 ["Ange destination","Senaste destinationer","Ruttalternativ","Undvik motorvägar","Undvik avgiftsbelagda vägar","Visa trafikinformation","Visa på kartan"]]
S["da"] = [["Lyd","Skærm","Sprog","Dato og klokkeslæt","Forbindelse","Køretøjsindstillinger","Førerassistance","Softwareopdatering","Nulstil til fabriksindstillinger"],
 ["Tilslut din smartphone via Bluetooth","Parrede enheder","Tilføj ny enhed","Android Auto","Trådløs Apple CarPlay","Wi-Fi-hotspot","Fjern alle enheder"],
 ["Indtast destination","Seneste destinationer","Ruteindstillinger","Undgå motorveje","Undgå betalingsveje","Vis trafikinformation","Vis på kortet"]]
S["nb"] = [["Lyd","Skjerm","Språk","Dato og klokkeslett","Tilkobling","Kjøretøyinnstillinger","Førerassistanse","Programvareoppdatering","Tilbakestill til fabrikkinnstillinger"],
 ["Koble til smarttelefonen via Bluetooth","Parede enheter","Legg til ny enhet","Android Auto","Trådløs Apple CarPlay","Wi-Fi-sone","Fjern alle enheter"],
 ["Angi reisemål","Siste reisemål","Rutealternativer","Unngå motorveier","Unngå bomveier","Vis trafikkinformasjon","Vis på kartet"]]
S["fi"] = [["Ääni","Näyttö","Kieli","Päivämäärä ja kellonaika","Yhteydet","Ajoneuvon asetukset","Kuljettajan apujärjestelmät","Ohjelmistopäivitys","Palauta tehdasasetukset"],
 ["Yhdistä älypuhelin Bluetoothilla","Paritetut laitteet","Lisää uusi laite","Android Auto","Langaton Apple CarPlay","Wi-Fi-hotspot","Poista kaikki laitteet"],
 ["Anna määränpää","Viimeisimmät määränpäät","Reittiasetukset","Vältä moottoriteitä","Vältä maksullisia teitä","Näytä liikennetiedot","Näytä kartalla"]]
S["sl"] = [["Zvok","Zaslon","Jezik","Datum in ura","Povezljivost","Nastavitve vozila","Pomoč vozniku","Posodobitev programske opreme","Ponastavi na tovarniške nastavitve"],
 ["Povežite pametni telefon prek Bluetootha","Seznanjene naprave","Dodaj novo napravo","Android Auto","Brezžični Apple CarPlay","Dostopna točka Wi-Fi","Odstrani vse naprave"],
 ["Vnesite cilj","Zadnji cilji","Možnosti poti","Izogibaj se avtocestam","Izogibaj se cestninam","Prikaži prometne informacije","Prikaži na zemljevidu"]]
S["hr"] = [["Zvuk","Zaslon","Jezik","Datum i vrijeme","Povezivost","Postavke vozila","Pomoć vozaču","Ažuriranje softvera","Vrati na tvorničke postavke"],
 ["Povežite pametni telefon putem Bluetootha","Upareni uređaji","Dodaj novi uređaj","Android Auto","Bežični Apple CarPlay","Wi-Fi pristupna točka","Ukloni sve uređaje"],
 ["Unesite odredište","Nedavna odredišta","Opcije rute","Izbjegavaj autoceste","Izbjegavaj cestarine","Prikaži informacije o prometu","Prikaži na karti"]]
S["ru"] = [["Звук","Дисплей","Язык","Дата и время","Подключения","Настройки автомобиля","Системы помощи водителю","Обновление программного обеспечения","Сброс до заводских настроек"],
 ["Подключите смартфон через Bluetooth","Сопряжённые устройства","Добавить новое устройство","Android Auto","Беспроводной Apple CarPlay","Точка доступа Wi-Fi","Удалить все устройства"],
 ["Введите пункт назначения","Недавние пункты назначения","Параметры маршрута","Избегать автомагистралей","Избегать платных дорог","Показать информацию о пробках","Показать на карте"]]
S["bg"] = [["Звук","Дисплей","Език","Дата и час","Свързаност","Настройки на автомобила","Асистенти на водача","Актуализация на софтуера","Възстановяване на фабричните настройки"],
 ["Свържете смартфона си чрез Bluetooth","Сдвоени устройства","Добавяне на ново устройство","Android Auto","Безжичен Apple CarPlay","Wi-Fi точка за достъп","Премахване на всички устройства"],
 ["Въведете дестинация","Скорошни дестинации","Опции за маршрута","Избягване на магистрали","Избягване на платени пътища","Показване на трафик информация","Показване на картата"]]
S["el"] = [["Ήχος","Οθόνη","Γλώσσα","Ημερομηνία και ώρα","Συνδεσιμότητα","Ρυθμίσεις οχήματος","Υποστήριξη οδηγού","Ενημέρωση λογισμικού","Επαναφορά εργοστασιακών ρυθμίσεων"],
 ["Συνδέστε το smartphone μέσω Bluetooth","Συζευγμένες συσκευές","Προσθήκη νέας συσκευής","Android Auto","Ασύρματο Apple CarPlay","Σημείο πρόσβασης Wi-Fi","Αφαίρεση όλων των συσκευών"],
 ["Εισαγωγή προορισμού","Πρόσφατοι προορισμοί","Επιλογές διαδρομής","Αποφυγή αυτοκινητοδρόμων","Αποφυγή διοδίων","Εμφάνιση πληροφοριών κυκλοφορίας","Εμφάνιση στον χάρτη"]]
S["ar"] = [["الصوت","الشاشة","اللغة","التاريخ والوقت","الاتصال","إعدادات المركبة","مساعدة السائق","تحديث البرنامج","إعادة الضبط إلى إعدادات المصنع"],
 ["قم بتوصيل هاتفك الذكي عبر Bluetooth","الأجهزة المقترنة","إضافة جهاز جديد","Android Auto","Apple CarPlay اللاسلكي","نقطة اتصال Wi-Fi","إزالة جميع الأجهزة"],
 ["أدخل الوجهة","الوجهات الأخيرة","خيارات المسار","تجنب الطرق السريعة","تجنب الطرق ذات الرسوم","عرض معلومات المرور","عرض على الخريطة"]]
S["he"] = [["צליל","תצוגה","שפה","תאריך ושעה","קישוריות","הגדרות רכב","סיוע לנהג","עדכון תוכנה","איפוס להגדרות היצרן"],
 ["חבר את הסמארטפון באמצעות Bluetooth","מכשירים מזווגים","הוסף מכשיר חדש","Android Auto","Apple CarPlay אלחוטי","נקודה חמה Wi-Fi","הסר את כל המכשירים"],
 ["הזן יעד","יעדים אחרונים","אפשרויות מסלול","הימנע מכבישים מהירים","הימנע מכבישי אגרה","הצג מידע תנועה","הצג במפה"]]
S["fa"] = [["صدا","نمایشگر","زبان","تاریخ و ساعت","اتصال","تنظیمات خودرو","کمک راننده","به‌روزرسانی نرم‌افزار","بازنشانی به تنظیمات کارخانه"],
 ["گوشی هوشمند خود را از طریق Bluetooth متصل کنید","دستگاه‌های جفت‌شده","افزودن دستگاه جدید","Android Auto","Apple CarPlay بی‌سیم","نقطه اتصال Wi-Fi","حذف همه دستگاه‌ها"],
 ["مقصد را وارد کنید","مقصدهای اخیر","گزینه‌های مسیر","اجتناب از بزرگراه‌ها","اجتناب از جاده‌های عوارضی","نمایش اطلاعات ترافیک","نمایش روی نقشه"]]
S["zh-cn"] = [["声音","显示","语言","日期和时间","连接","车辆设置","驾驶员辅助","软件更新","恢复出厂设置"],
 ["通过 Bluetooth 连接您的智能手机","已配对设备","添加新设备","Android Auto","无线 Apple CarPlay","Wi-Fi 热点","删除所有设备"],
 ["输入目的地","最近的目的地","路线选项","避开高速公路","避开收费道路","显示交通信息","在地图上显示"]]
S["ja"] = [["サウンド","ディスプレイ","言語","日付と時刻","接続","車両設定","運転支援","ソフトウェアアップデート","工場出荷時設定に戻す"],
 ["Bluetoothでスマートフォンを接続","ペアリング済みデバイス","新しいデバイスを追加","Android Auto","ワイヤレス Apple CarPlay","Wi-Fiホットスポット","すべてのデバイスを削除"],
 ["目的地を入力","最近の目的地","ルートオプション","高速道路を避ける","有料道路を避ける","交通情報を表示","地図に表示"]]
S["ko"] = [["사운드","디스플레이","언어","날짜 및 시간","연결","차량 설정","운전자 보조","소프트웨어 업데이트","공장 초기화"],
 ["Bluetooth로 스마트폰 연결","페어링된 기기","새 기기 추가","Android Auto","무선 Apple CarPlay","Wi-Fi 핫스팟","모든 기기 삭제"],
 ["목적지 입력","최근 목적지","경로 옵션","고속도로 피하기","유료 도로 피하기","교통 정보 표시","지도에 표시"]]

# ═════════════════════════════════════════════════════════════════════════════
#  TESTS
# ═════════════════════════════════════════════════════════════════════════════
import collections, zlib
UNSUPPORTED = {"el", "he"}          # PaddleOCR 2.x has no model -> expected ERROR
SUPPORTED = [l for l in S if l not in UNSUPPORTED]
failures = []

def check(ok, msg):
    if not ok:
        failures.append(msg)

def noisy(t, rng, rate):
    out = []
    for ch in t:
        if ch.isalpha() and rng.random() < rate:
            k = rng.random()
            if k < 0.4: continue
            elif k < 0.7: out.append(rng.choice("aeiornstl"))
            else: out.append(ch + ch)
        else:
            out.append(ch)
    return "".join(out)

def main():
    lc = load_lc()
    print(f"lingua={lc.LINGUA_AVAILABLE} langdetect={lc.LANGDETECT_AVAILABLE}\n")

    # 1. correct language must PASS
    n = ok = 0
    for lang in SUPPORTED:
        for si, scr in enumerate(S[lang]):
            for noise in (False, True):
                r = run(lc, lang, scr, rtl=lang in RTL, noise=noise, rng=random.Random(si))
                n += 1; ok += r["status"] == "PASS"
                check(r["status"] == "PASS", f"[1] {lang} screen{si} noise={noise}: {r['status']} {r['detail'][:80]}")
    print(f"1. Correct language -> PASS ............ {ok}/{n}")

    # 2. OCR-unsupported languages must give an explicit ERROR, never a silent result
    n = ok = 0
    for lang in UNSUPPORTED:
        r = run(lc, lang, S[lang][0], rtl=lang in RTL); n += 1; ok += r["status"] == "ERROR"
        check(r["status"] == "ERROR", f"[2] {lang}: {r['status']}")
    print(f"2. Unsupported OCR -> explicit ERROR ... {ok}/{n}")

    # 3. UI still in English while another language is expected -> never PASS
    leaks = []
    for lang in SUPPORTED:
        if lang == "en": continue
        for si, scr in enumerate(S["en"]):
            if run(lc, lang, scr, rtl=lang in RTL, rng=random.Random(si))["status"] == "PASS":
                leaks.append((lang, si))
    check(not leaks, f"[3] untranslated English accepted: {leaks}")
    print(f"3. Untranslated (English) UI never PASS  {'OK' if not leaks else 'LEAKS: %s' % leaks}")

    # 4. look-alike languages must not be confused
    pairs = [("cs","sk"),("sk","cs"),("es","pt"),("pt","es"),("es","it"),("it","es"),("da","nb"),("nb","da"),
             ("sv","nb"),("nb","sv"),("hr","sl"),("sl","hr"),("ru","bg"),("bg","ru"),("ar","fa"),("fa","ar"),
             ("de","nl"),("nl","de"),("fr","it"),("pl","cs"),("hu","fi"),("fi","hu"),("ro","it"),
             ("ja","zh-cn"),("zh-cn","ja"),("ko","ja")]
    leaks = []
    for a, b in pairs:
        for si, scr in enumerate(S[a]):
            if run(lc, b, scr, rtl=a in RTL, rng=random.Random(si))["status"] == "PASS":
                leaks.append((a, b, si))
    check(not leaks, f"[4] look-alike accepted: {leaks}")
    print(f"4. Look-alike languages never PASS ..... {'OK' if not leaks else 'LEAKS: %s' % leaks}")

    # 5. English expected, other language shown -> never PASS
    leaks = [(a, si) for a in SUPPORTED if a != "en" for si, scr in enumerate(S[a])
             if run(lc, "en", scr, rtl=a in RTL, rng=random.Random(si))["status"] == "PASS"]
    check(not leaks, f"[5] English expected but other language accepted: {leaks}")
    print(f"5. English expected, other UI never PASS {'OK' if not leaks else 'LEAKS: %s' % leaks}")

    # 6. OCR character noise: no false FAIL, no false PASS
    for rate in (0.03, 0.06):
        c = collections.Counter()
        for lang in SUPPORTED:
            for trial in range(4):
                rng = random.Random(zlib.crc32(f"{lang}{trial}".encode()))
                lines = [noisy(t, rng, rate) for t in S[lang][trial % 3]]
                st = run(lc, lang, lines, rtl=lang in RTL, rng=rng, conf_lo=0.6, noise=True)["status"]
                c[st] += 1
                check(st != "FAIL", f"[6] noise {rate:.0%} {lang}: false FAIL")
        print(f"6. OCR noise {rate:.0%}: {dict(c)}")
    leaks = []
    for lang in SUPPORTED:
        if lang == "en": continue
        for t in range(3):
            rng = random.Random(t)
            lines = [noisy(x, rng, 0.04) for x in S["en"][t]]
            if run(lc, lang, lines, rtl=lang in RTL, rng=rng, conf_lo=0.6, noise=True)["status"] == "PASS":
                leaks.append((lang, t))
    check(not leaks, f"[6b] noisy English accepted: {leaks}")
    print(f"   noisy untranslated UI never PASS .... {'OK' if not leaks else 'LEAKS: %s' % leaks}")

    # 7. code spellings
    for exp, scr in (("no","nb"),("nb","nb"),("zh-cn","zh-cn"),("zh-tw","zh-cn"),("zh","zh-cn")):
        st = run(lc, exp, S[scr][0])["status"]
        check(st == "PASS", f"[7] expected={exp}: {st}")
    print("7. Code spellings (no/nb, zh/zh-cn/zh-tw) accepted")

    # 8. map screens with German street names must not hard-FAIL
    st = run(lc, "en", ["Lacki","Home","Work","Klererei-Ring","Ludwig-Erhard-Allee","Nord","Sud",
                        "Keine Quelle gewählt","No source selected"])["status"]
    check(st != "FAIL", f"[8] map screen hard FAIL: {st}")
    print(f"8. Map screen with street names ........ {st} (must not be FAIL)")

    # 9. wrong-language screen: its words must be marked as foreign (red), not left green.
    #    (real case: Spanish UI while English expected; "Ajustes", "Pantalla"... stayed green)
    es_screen = ["Ajustes","Sistema","Conexiones","Ajustes de sonido.","Pantalla",
                 "Ajustes del vehiculo.","Asistente por voz CUPRA Assistant","Privacidad",
                 "Notificaciones","Almacenamiento","Aplicaciones","Navegacion","Sonido","Usuarios"]
    r = run(lc, "en", es_screen)
    flagged = set(r["foreign_analysis"]["foreign_words"])
    share = sum(1 for l in es_screen if l in flagged) / len(es_screen)
    check(r["status"] == "FAIL", f"[9] Spanish screen, English expected: {r['status']}")
    check(share >= 0.80, f"[9] only {share:.0%} of Spanish lines flagged as foreign")
    print(f"9. Spanish UI, English expected -> {r['status']}, {share:.0%} of lines marked foreign (red)")
    clean = sum(len(run(lc, l, S[l][i], rtl=l in RTL)["foreign_analysis"].get("foreign_words", []))
                for l in SUPPORTED for i in range(3))
    check(clean == 0, f"[9b] {clean} false 'foreign' marks on correct-language screens")
    print(f"   correct-language screens: {clean} false foreign marks")

    # 10. details seen in a real report
    r = run(lc, "en", ["Menu de aplicaciones","Digital Key","CUPRA Assistant","Privacidad","AEM",
                       "CariadVehicle Test","Ajustes","Ayuda","Charging Stations","Datos de viaje",
                       "Dev Tools","ESMTestApp","EsoUsbHttp"])
    fw = set(r["foreign_analysis"]["foreign_words"])
    check("EsoUsbHttp" not in fw, "[10] app identifier 'EsoUsbHttp' marked as foreign")
    check(r["status"] == "FAIL", f"[10] mostly-Spanish screen, weak detector -> {r['status']} (want FAIL)")
    r2 = run(lc, "en", ["Ajustes","Asistente por voz CUPRA Assistant","Notificaciones","Privacidad","Aplicaciones","Almacenamiento"])
    check("Notificaciones" in set(r2["foreign_analysis"]["foreign_words"]),
          "[10] 'Notificaciones' wrongly treated as the universal term 'notifications'")
    r3 = run(lc, "en", ["St. Johannis","SandrartstraBe","Adam-Kraft-StraBe","Altstadt-St. Sebald",
                        "Altstadt-St. Lorenz","Neue Gasse","KarolinenstraBe"])
    check(not r3["foreign_analysis"]["foreign_words"], f"[10] place names marked foreign: {r3['foreign_analysis']['foreign_words']}")
    print(f"10. App ids / cognates / place names / weak-detector Spanish: {r['status']}")

    print("\n" + ("ALL CHECKS PASSED" if not failures else f"{len(failures)} PROBLEM(S):"))
    for f in failures[:40]: print("  -", f)
    sys.exit(1 if failures else 0)

if __name__ == "__main__":
    main()
