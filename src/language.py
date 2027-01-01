"""The language of everything shown on the Presto and its setup pages. Changed in the settings.

The code has the English texts; FINNISH translates them. {} and {names} are filled in after translating.
"""

LANGUAGES = {"en": "English", "fi": "Suomi"}

FINNISH = {
    # Facts
    "Your #{} track this month": "Sijalla #{} kuukauden kappaleissasi",
    "Your #{} artist this month": "Sijalla #{} kuukauden artisteissasi",

    # Idle covers
    "Your #{} track of the past 6 months": "Sijalla #{} puolen vuoden kappaleissasi",
    "Your #{} track of the past year": "Sijalla #{} vuoden kappaleissasi",
    "Your #{} artist of the past 6 months": "Sijalla #{} 6 kuukauden artisteissasi",
    "Your #{} artist of the past year": "Sijalla #{} vuoden artisteissasi",

    # Problems
    "No WiFi connection": "Ei WiFi-yhteyttä",
    "Can't reach Spotify": "Spotify:n ei saada yhteyttä",
    "No active Spotify player": "Ei aktiivista Spotify-soitinta",
    "Spotify API-limit reached, {}min left": "Spotify API-raja täynnä, {}min jäljellä",
    "Spotify API-limit reached, {}h left": "Spotify API-raja täynnä, {}h jäljellä",
    "Spotify error {}": "Spotify-virhe {}",
    "Default player {} is offline": "Oletussoitin {} ei ole verkossa",
    "Default player {} isn't active": "Oletussoitin {} ei ole aktiivinen",
    "No active player and no default player set": "Ei aktiivista soitinta eikä oletussoitinta",
    "This track has no album art": "Kappaleella ei ole kansikuvaa",
    "Couldn't load the album art": "Kansikuvan lataus epäonnistui",
    "Nothing is playing": "Mitään ei ole soimassa",

    # Menu
    "Menu": "Valikko",
    "Close": "Sulje",
    "Back": "Takaisin",
    "Needs access": "Vaatii luvan",
    "My music": "Oma musiikki",
    "Add to liked songs": "Tykkää kappaleesta",
    "Settings": "Asetukset",
    "WiFi setup": "WiFi-asetukset",
    "Song is already in Liked songs": "Kappale on jo tykätyissä",
    "Play artist": "Soita artistia",
    "Play album": "Soita albumi",
    "Not on Spotify": "Ei Spotifyssa",
    "Adding...": "Lisätään...",
    "Added to Liked songs": "Lisätty tykättyihin",
    "Couldn't add the track": "Lisäys epäonnistui",
    "Loading...": "Ladataan...",
    "Couldn't load your top tracks": "Kappaleita ei voitu ladata",
    "Couldn't load your top artists": "Artisteja ei voitu ladata",
    "Tracks": "Kappaleet",
    "Artists": "Artistit",
    "Top": "Top",
    "Rising": "Nousussa",
    "Ranked higher now": "Sijoitus noussut",
    "Forgotten": "Unohdetut",
    "Played less lately": "Nyt vähemmällä",
    "Surprise me": "Yllätä minut",
    "Up to 50 random top tracks of the past year": "Max. 50 satunnaista vuoden top-kappaletta",
    "Nothing here yet": "Täällä ei ole vielä mitään",
    "Your top lists change as you listen": "Top-listasi muuttuvat kuuntelun myötä",
    "Top tracks": "Top-kappaleet",
    "Top artists": "Top-artistit",
    "4 weeks": "4 viikkoa",
    "6 months": "6 kuukautta",
    "1 year": "1 vuosi",
    "Starting...": "Käynnistetään...",
    "Couldn't play this": "Toisto epäonnistui",
    "Play this track": "Soita tämä kappale",
    "Play this artist": "Soita tätä artistia",
    "Go to player": "Soittimeen",
    "Go to settings": "Asetuksiin",
    "No active Spotify player": "Ei aktiivista Spotify-soitinta",
    "Start setup": "Aloita asennus",
    "IP address": "IP-osoite",
    "MAC address": "MAC-osoite",
    "Not connected": "Ei yhteyttä",

    # Settings
    "While playing": "Musiikin soidessa",
    "Spotify access": "Spotifyn luvat",
    "Language": "Kieli",
    "Album and year": "Albumi ja vuosi",
    "Your top list ranks": "Sijat top-listoillasi",
    "Track info": "Kappaletiedot",
    "Always": "Aina",
    "Track changes & when paused": "Kappaleen vaihtuessa ja tauolla",
    "Changes & paused": "Vaihtuessa ja tauolla",
    "Track changes only": "Vain kappaleen vaihtuessa",
    "Changes only": "Vain vaihtuessa",
    "Progress line": "Edistymispalkki",
    "Idle screen": "Lepotilan näyttö",
    "Covers": "Kannet",
    "Clock": "Kello",
    "Top lists from": "Top-listat ajalta",
    "All": "Kaikki",
    "Turn screen off": "Sammuta näyttö",
    "After {}min": "{}min jälkeen",
    "After {}s": "{}s jälkeen",
    "Never": "Ei koskaan",
    "Show idle screen": "Siirry lepotilaan",
    "Clock style": "Kellon tyyli",
    "Digital": "Digitaalinen",
    "Analog": "Analoginen",
    "Detect time zone": "Tunnista aikavyöhyke",
    "Time zone": "Aikavyöhyke",
    "Time zone, UTC": "Aikavyöhyke, UTC",
    "Detecting time zone...": "Tunnistetaan aikavyöhykettä...",
    "Time zone found": "Aikavyöhyke löytyi",
    "Couldn't detect the time zone": "Aikavyöhykettä ei löytynyt",
    "Automatic summer time": "Automaattinen kesäaika",
    "Off": "Ei mitään",
    "About the clock": "Tietoja kellosta",
    "Time": "Aika",
    "From Spotify": "Haetaan Spotify:stä",
    "Time zone, detected automatically": "Aikavyöhyke, automaattisesti tunnistettu",
    "From the last Sunday of March": "Maaliskuun viimeisestä sunnuntaista",
    "to the last Sunday of October": "lokakuun viimeiseen sunnuntaihin",
    "From the second Sunday of March": "Maaliskuun 2. sunnuntaista",
    "to the first Sunday of November": "marraskuun 1. sunnuntaihin",
    "From the first Sunday of October": "Lokakuun 1. sunnuntaista",
    "to the first Sunday of April": "huhtikuun 1. sunnuntaihin",
    "From the last Sunday of September": "Syyskuun viime sunnuntaista",
    "Default player": "Oletussoitin",
    "Not chosen": "Ei valittu",
    "Couldn't list the players": "Soittimia ei saatu haettua",
    "No default player": "Ei oletussoitinta",
    "Only the default player": "Vain oletussoitin",
    "Control only the default player": "Ohjaa vain oletussoitinta",
    "When there is no active player, music will start on this player. Only a player that's online can start playing music.": "Kun mikään soitin ei ole aktiivinen, käytetään tätä soitinta. Vain verkossa oleva laite voi aloittaa toiston.",
    "Only some players stay online all the time, mainly speakers with Spotify built in and computers with Spotify open. Phones, for example, go offline soon after Spotify moves to the background.": "Vain osa soittimista pysyy aina verkossa, lähinnä kaiuttimet, joissa on Spotify sisäänrakennettuna, ja tietokoneet, joilla Spotify on auki. Esimerkiksi puhelimet putoavat verkosta pian sen jälkeen, kun Spotify siirtyy taustalle.",
    "App info": "Sovellustiedot",
    "Version": "Versio",
    "Checking for updates...": "Tarkistetaan päivityksiä...",
    "Up to date": "Ajan tasalla",
    "New version available: {}": "Uusi versio saatavilla: {}",
    "Couldn't check for updates": "Päivityksiä ei voitu tarkistaa",

    # Startup and WiFi setup
    "Connecting to WiFi": "Yhdistetään WiFi-verkkoon",
    "Loading Spotify": "Ladataan Spotify",
    "WiFi not set up": "WiFi-asetukset puuttuvat",
    "Tap the screen to set up WiFi": "Aseta WiFi napauttamalla näyttöä",
    "Wrong WiFi password": "Väärä WiFi-salasana",
    "WiFi network not found": "WiFi-verkkoa ei löydy",
    "Can't connect to WiFi": "WiFiin ei voida yhdistää",
    "Network: {}": "Verkko: {}",
    "Retrying. Tap the screen to change WiFi-settings.": "Yritetään uudelleen. Vaihda WiFi napauttamalla.",
    "Starting WiFi setup...": "Avataan WiFi-asetuksia...",
    "Looking for WiFi networks": "Etsitään WiFi-verkkoja",
    "WiFi saved": "WiFi tallennettu",
    "Restarting...": "Käynnistetään uudelleen...",
    "Password:": "Salasana:",
    "or, with mobile": "tai mobiilidata pois",
    "data off, open": "kytkettynä, avaa",
    "Tap the screen to cancel": "Peruuta napauttamalla näyttöä",
    "1. Scan to join": "1. Liity verkkoon",
    "the network": "",
    "2. Tap \"Sign in\"": "2. Paina \"Kirjaudu\"",
    "on your phone": "puhelimessasi",

    # Spotify login
    "Can't start the login page": "Kirjautumissivu ei aukea",
    "Restart the Presto and try again": "Uudelleenkäynnistä Presto ja yritä uudelleen",
    "No Spotify login yet": "Spotify:n ei ole vielä kirjauduttu",
    "Connect to Spotify": "Yhdistä Spotify:n",
    "Spotify app rejected": "Spotify hylkäsi sovelluksen",
    "Spotify login expired": "Spotify-kirjautuminen vanhentui",
    "Scan to log in (phone on same WiFi)": "Kirjaudu QR-koodilla (samasta WiFi-verkosta)",
    "To log in, open this on a phone": "Kirjautuaksesi avaa tämä puhelimella",
    "on the same WiFi:": "samassa WiFi-verkossa:",
    "Run adhoc/generate_token.sh": "Aja adhoc/generate_token.sh",
    "and update secrets.py": "ja päivitä secrets.py",
    "Check client_id and client_secret": "Tarkista client_id ja client_secret",
    "in secrets.py, and that the app is": "secrets.py:ssä ja että sovellus on",
    "enabled in the Spotify dashboard.": "käytössä Spotifyn hallintapaneelissa.",
    "Then restart the Presto.": "Käynnistä Presto sitten uudelleen.",
    "Logged in": "Kirjauduttu sisään",
    "Starting player...": "Käynnistetään soitin...",

    # Both setup pages
    "Not found.": "Sivua ei löydy.",

    # WiFi setup page
    "Network": "Verkko",
    "Other (type its name below)": "Muu (kirjoita nimi alle)",
    "Other network": "Muu verkko",
    "Only needed if your network isn't in the list above.": "Tarvitaan vain, jos verkkosi ei ole yllä olevassa listassa.",
    "Password": "Salasana",
    "Leave empty for an open network.": "Jätä tyhjäksi, jos verkko on avoin.",
    "Save and restart": "Tallenna ja käynnistä uudelleen",
    "Saved. The Presto restarts now and connects to <b>{ssid}</b>. You can switch your phone back to your usual WiFi.":
        "Tallennettu. Presto käynnistyy nyt uudelleen ja yhdistää verkkoon <b>{ssid}</b>. "
        "Voit vaihtaa puhelimesi takaisin tavalliseen WiFi-verkkoosi.",
    "Choose the WiFi network the Presto should use and enter its password.":
        "Valitse WiFi-verkko johon Presto yhdistetään ja anna sen salasana.",
    "Choose a network from the list, or type its name (at most 32 characters).":
        "Valitse verkko listasta tai kirjoita sen nimi (enintään 32 merkkiä).",
    "Leave the password empty for an open network.":
        "Jätä salasana tyhjäksi jos verkko on avoin.",

    # Login page
    "Spotify login": "Spotify-kirjautuminen",
    "Top tracks and artists": "Kuuntelutilastot",
    "See your top tracks and artists. Used for your rankings, the My music menu and the idle screen. Only saved on "
    "the Presto.":
        "Näe top-kappaleesi ja -artistisi. Käytetään kuuntelutilastoihin, Oma musiikki -valikkoon ja lepotilan näyttöön. "
        "Tiedot tallennetaan vain Prestoon.",
    "Check if the track that's playing is in your liked songs and add it, from the Presto's menu.":
        "Tarkista, onko soiva kappale tykätyissä kappaleissasi, ja lisää se niihin Preston valikosta.",
    "Optional extras. The player works without them, and you can add them later in the Presto's settings.":
        "Valinnaiset lisäominaisuudet. Soitin toimii ilman niitä, ja voit lisätä ne myöhemmin Preston asetuksista.",
    "Unticking a box doesn't take back access you gave earlier. For that, remove the app on {account_link} and log "
    "in again.":
        "Rastin poistaminen ei peru aiemmin antamaasi lupaa. Peru lupa poistamalla sovellus {account_link} ja "
        "kirjaudu sitten uudelleen.",
    "Spotify's account page": "Spotifyn tilisivulla",
    "Log in to Spotify": "Kirjaudu Spotify:n",
    "Log in if asked, then tap <b>Agree</b>.": "Kirjaudu pyydettäessä ja valitse sitten <b>Hyväksy</b> (Agree).",
    "Spotify then sends you to a page that won't load (\"This site can't be reached\"). That's expected. Copy the "
    "<b>whole address</b> from the address bar. It starts with <code>{redirect_uri}</code>.":
        "Spotify ohjaa sinut sitten sivulle, joka ei lataudu (\"Sivustoon ei saada yhteyttä\"). Niin kuuluukin käydä. "
        "Kopioi <b>koko osoite</b> osoiteriviltä. Se alkaa <code>{redirect_uri}</code>.",
    "Come back to this tab, paste the address below, and submit.":
        "Palaa tähän välilehteen, liitä osoite alle ja valitse Lähetä.",
    "Submit": "Lähetä",
    "The address works only once and expires about 10 minutes after you tap Agree. If it fails, start again from "
    "step 1.":
        "Osoite toimii vain kerran ja vanhenee noin 10 minuutissa. Jos se ei toimi, aloita uudelleen "
        "kohdasta 1.",
    "Continue to Spotify": "Jatka Spotify:n",
    "Use a different Spotify app": "Käytä toista Spotify-sovellusta",
    "In the {dashboard_link}, create an app with the Redirect URI <code>{redirect_uri}</code> and the <b>Web API</b> "
    "box ticked. Then copy its <b>Client ID</b> and <b>Client Secret</b> from the app's settings.":
        "Luo sovellus {dashboard_link}. Anna sen Redirect URI -osoitteeksi <code>{redirect_uri}</code> ja rastita "
        "<b>Web API</b>. Kopioi sitten <b>Client ID</b> ja <b>Client Secret</b> sovelluksen asetuksista.",
    "Spotify developer dashboard": "Spotifyn kehittäjäsivulla",
    "Next": "Seuraava",
    "Logged in. The Presto is starting the player, so you can close this page.":
        "Kirjautuminen onnistui. Presto käynnistyy, voit sulkea tämän sivun.",
    "Spotify rejected the app's Client ID or Secret ({}). Check them in the dashboard and enter them again.":
        "Spotify hylkäsi sovelluksen Client ID:n tai Secretin ({}). Tarkista ne kehittäjäsivulta ja anna ne uudelleen.",
    "Connect this Presto to your Spotify account. First, enter your Spotify app's details.":
        "Yhdistä Presto Spotify-tiliisi. Anna ensin Spotify-sovelluksesi tiedot.",
    "Already checking, please wait a moment and reload.": "Tarkistus on jo käynnissä. Odota hetki ja lataa sivu uudelleen.",
    "Spotify rejected these details: {}. Check them and try again.":
        "Spotify hylkäsi nämä tiedot: {}. Tarkista ne ja yritä uudelleen.",
    "Spotify accepted the app's details. Now log in:": "Spotify hyväksyi sovelluksen tiedot. Kirjaudu nyt sisään:",
    "Connect this Presto to your Spotify account in three steps:": "Yhdistä Presto Spotify-tiliisi kolmessa vaiheessa:",
    "Spotify no longer accepts this Presto's login. Renew it in three steps:":
        "Spotify ei enää hyväksy Preston kirjautumista. Uusi se kolmessa vaiheessa:",
    "Change what this Presto may access, in three steps:": "Muuta Preston lupia kolmessa vaiheessa:",
    "The feature you tapped needs <b>{}</b>, so tick it below.": "Valitsemasi toiminto vaatii luvan <b>{}</b>, joten rastita se alta.",
    "Already checking a login, please wait a moment and reload.":
        "Kirjautumista tarkistetaan jo. Odota hetki ja lataa sivu uudelleen.",
    "Spotify returned \"{}\". Tap Agree on the Spotify page to allow access.":
        "Spotify vastasi \"{}\". Anna lupa valitsemalla Spotifyn sivulla Hyväksy (Agree).",
    "That doesn't look like the address Spotify sent you to. Copy the whole address, including the part after "
    "\"?code=\".":
        "Tämä ei näytä osoitteelta, johon Spotify ohjasi sinut. Kopioi koko osoite, myös kohdan \"?code=\" jälkeinen osa.",
    "That address is from a different login attempt. Tap \"Log in to Spotify\" below and use the new address.":
        "Osoite on toisesta kirjautumisyrityksestä. Valitse alta \"Kirjaudu Spotify:n\" ja käytä uutta osoitetta.",
    "Spotify rejected the login: {}. The address may have expired or already been used, so start again from step 1.":
        "Spotify hylkäsi kirjautumisen: {}. Osoite on voinut vanhentua tai se on jo käytetty, joten aloita uudelleen "
        "kohdasta 1.",
}

_texts = {}


def use(code):
    """Switches to one of LANGUAGES."""
    global _texts
    _texts = FINNISH if code == "fi" else {}


def tr(text):
    """Returns an English text in the current language."""
    return _texts.get(text, text)


def localize(template):
    """Translates the [[texts in double brackets]] of a page template. They may be split over lines."""
    parts = template.split("[[")
    out = [parts[0]]
    for part in parts[1:]:
        text, rest = part.split("]]", 1)
        out.append(tr(" ".join(text.split())))
        out.append(rest)
    return "".join(out)
