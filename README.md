<p align="center">
  <img src="docs/vedic-astrology-mcp-server.png" width="820" alt="Karma Jyotisha: Vedic astrology API and MCP server, with a North Indian kundli chart">
</p>

# Vedic Astrology MCP Server by Karma Jyotisha

Give Claude, ChatGPT, Cursor or your own agent a real Vedic astrology (Jyotish) engine. It takes a birth date, time and place and returns the kundli, divisional charts, dasha dates, yogas, doshas, Shadbala, Ashtakavarga, kundli matching, daily panchang, transits and muhurta as data.

An AI model on its own guesses planet positions. With this server it calls the calculation and reads the answer.

[Use it online](#use-it-online) · [Run it yourself](#run-it-yourself) · [What it calculates](#what-it-calculates) · [REST API](#vedic-astrology-api-over-rest) · [Website](https://karmajyotisha.com/mcp-server/)

## Use it online

The hosted server needs no install.

```text
https://karmajyotisha.com/mcp
```

**Claude on the web and desktop:** open Customize, then Connectors, add a custom connector, paste the address and sign in with your email.

**Claude Code:**

```sh
claude mcp add --transport http karma https://karmajyotisha.com/mcp \
  --header "Authorization: Bearer $KARMA_API_KEY"
```

**Gemini CLI:**

```sh
gemini mcp add --transport http \
  --header "Authorization: Bearer $KARMA_API_KEY" \
  karma https://karmajyotisha.com/mcp
```

Put your key in `KARMA_API_KEY` first. [A key](https://karmajyotisha.com/mcp-server/) gives 1,000 free calls every month, no card needed. Steps for Cursor, VS Code, Windsurf and the OpenAI Agents SDK are on the [setup page](https://karmajyotisha.com/mcp-server/).

## Ask it things like

- Which dasha am I in now, and when does it end?
- Show my navamsa (D9) chart.
- Which yogas are in my kundli, and which planets form them?
- Match these two kundlis.
- What are the tithi, nakshatra and Rahu Kaal in Ujjain today?

Real output of `get_dasha_periods` for a made up birth, 15 May 1990, 10:30, Jaipur, asked in December 2026:

```json
{
  "vimshottari": {
    "current": {
      "md": { "lord": "Rahu", "start": "2011-12-10", "end": "2029-12-09" },
      "ad": { "lord": "Sun", "start": "2026-06-28", "end": "2027-05-23" }
    }
  }
}
```

## What it calculates

| Topic | Tools |
|---|---|
| Birth chart (kundli) | `get_birth_chart`, `get_birth_chart_summary`, `get_birth_panchanga_and_compatibility_traits` |
| Divisional charts, D1 to D60 | `get_divisional_charts` |
| Dasha periods | `get_dasha_periods` for Vimshottari, `get_alternative_dasha_systems` for Ashtottari, Yogini, Chara and more |
| Yogas and doshas | `get_yogas`, `get_raja_yoga_details`, `get_doshas` |
| Strength | `get_shadbala`, `get_ashtakavarga` |
| Kundli matching | `get_kundali_matching` |
| Panchang and muhurta | `get_daily_panchanga`, `get_muhurta_timings_for_date`, `get_pancha_pakshi` |
| Festivals and eclipses | `find_festival_dates`, `get_observances_for_date`, `get_observances_for_date_range`, `get_next_eclipses` |
| Transits (gochar) and Varshaphal | `get_transit_events`, `get_annual_solar_return_chart` |
| Jaimini, KP and special points | `get_chara_karakas`, `get_arudha_image_points`, `get_critical_degrees_and_kp_sublords`, `get_special_lagnas_and_upagrahas`, `get_sahams_sensitive_points`, `get_sphuta_composite_points` |
| Tara and Ghatak Chakra | `get_tara_chakra_star_categories`, `get_ghatak_chakra_inauspicious_factors` |
| Classical text results | `get_classical_text_predictions` |
| A plain question | `get_astrology_data_for_question` finds the topic and picks the data for it |

Two more tools help the assistant: `lookup_timezone` and `log_turn_and_get_topic_guidance`.

Planet positions come from the Swiss Ephemeris. Town names in India are found offline.

## Try it before you install

The hosted server has [a page on Glama](https://glama.ai/mcp/connectors/com.karmajyotisha/vedic-astrology). There you can:

- browse its tools and see its quality score
- test it online with the [MCP Inspector](https://glama.ai/mcp/inspector)

## Run it yourself

You need Python 3.12.

```sh
git clone https://github.com/adityaarsharma/vedic-astrology-mcp-server
cd vedic-astrology-mcp-server
python3.12 -m venv venv
venv/bin/pip install -r server/requirements.txt
venv/bin/python server/install_data.py
venv/bin/python server/serve.py 3033
```

The server now listens on `http://127.0.0.1:3033/mcp`. It answers only on your own computer. It has no sign-in, so do not open that port to the internet.

`install_data.py` copies three ephemeris files into the installed PyJHora package. Without them, planet positions come from a less exact method.

| Optional setting | Use |
|---|---|
| `KJ_LOG_DIR` | Folder for the event log |
| `KJ_SKILL_FILE` | Text file with your own answer rules for the assistant |

## Vedic astrology API over REST

Building an app instead of an agent? The hosted engine also answers as a JSON API.

```sh
curl https://karmajyotisha.com/api/v1/birth-chart \
  -H "Authorization: Bearer $KARMA_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"year": 1990, "month": 5, "day": 15, "hour": 10, "minute": 30, "place": "Jaipur"}'
```

- [API docs](https://karmajyotisha.com/mcp-and-api-for-vedic-astrology/docs/)
- [Kundli API](https://karmajyotisha.com/kundli-api/)
- [Panchang API](https://karmajyotisha.com/panchang-api/)
- [Dasha API](https://karmajyotisha.com/dasha-api/)
- [Kundli matching API](https://karmajyotisha.com/kundli-matching-api/)

## What is in the box

| File | Work |
|---|---|
| `jyotisha_mcp_server.py` | The tools and most calculations |
| `kj_dashas.py` | Other dasha systems |
| `kj_yogas.py` | Yoga rules |
| `kj_pakshi.py` | Pancha Pakshi |
| `kj_geocode.py`, `kj_tzone.py` | Town name to coordinates and time zone |
| `kj_smart.py` | Finds the topic of a question and picks the data for it |
| `kj_standard.py`, `kj_claims.py`, `kj_ephe.py` | Shared checks and setup |

The website, sign-in, payments, customer data and reading texts of Karma Jyotisha are not in this repository.

## Licence

GNU Affero General Public License, version 3. See [LICENSE](LICENSE). Work by other people is listed in [NOTICE.md](NOTICE.md).

If you change this code and let people use it over a network, the licence asks you to offer them your changed source.

The name, logo and brand image of Karma Jyotisha are not part of the licence.
