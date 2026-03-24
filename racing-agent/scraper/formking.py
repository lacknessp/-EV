"""
Form King scraper — Playwright async scraper for formking.com.au.

Navigates the React SPA, scrapes Worksheet + Form + Speedmap tabs for each race
and returns validated RaceCard objects.
"""
from __future__ import annotations

import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Optional
from uuid import uuid4

from dotenv import load_dotenv
from playwright.async_api import async_playwright, Page, Browser, BrowserContext

from scraper.parser import (
    FormHistoryRow,
    LSColour,
    LSRatingEntry,
    LSRatings,
    Meeting,
    Race,
    RaceCard,
    Runner,
    Sectionals,
    Speedmap,
    SpeedmapRole,
    SpeedmapRunner,
)

load_dotenv()

FORMKING_URL = "https://formking.com.au"
FORMKING_EMAIL = os.getenv("FORMKING_EMAIL", "")
FORMKING_PASSWORD = os.getenv("FORMKING_PASSWORD", "")

DATA_DIR = Path(__file__).parent.parent / "data" / "races"
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Colour class → LSColour mapping (inspect Form King's CSS class names)
COLOUR_MAP: dict[str, LSColour] = {
    "green": LSColour.GREEN,
    "orange": LSColour.ORANGE,
    "red": LSColour.RED,
}


# ---------------------------------------------------------------------------
# Login
# ---------------------------------------------------------------------------

async def login(page: Page) -> None:
    await page.goto(FORMKING_URL, wait_until="networkidle")
    # Form King login form selectors — adjust if site changes
    await page.wait_for_selector("input[type='email'], input[name='email']", timeout=15000)
    await page.fill("input[type='email'], input[name='email']", FORMKING_EMAIL)
    await page.fill("input[type='password'], input[name='password']", FORMKING_PASSWORD)
    await page.click("button[type='submit'], button:has-text('Login'), button:has-text('Sign in')")
    # Wait for the meeting list to appear post-login
    await page.wait_for_selector("[data-testid='meeting-list'], .meeting-list, .meetings", timeout=20000)


# ---------------------------------------------------------------------------
# Meeting / race navigation helpers
# ---------------------------------------------------------------------------

async def get_meetings(page: Page, states: list[str], target_date: date) -> list[dict]:
    """
    Returns a list of meeting dicts: {track, track_code, state, date, element_selector}.
    Filters to only the requested states and date.
    """
    date_str = target_date.isoformat()
    meetings = []

    # Navigate to the date if there's a date picker
    try:
        await page.click(f"[data-date='{date_str}'], button:has-text('{date_str}')", timeout=5000)
    except Exception:
        pass  # Date may already be shown

    # Scrape meeting list rows
    meeting_rows = await page.query_selector_all(".meeting-row, [data-testid='meeting-row'], tr.meeting")
    for row in meeting_rows:
        try:
            state_el = await row.query_selector(".state, [data-state]")
            state_text = (await state_el.inner_text()).strip() if state_el else ""
            if states and state_text not in states:
                continue

            track_el = await row.query_selector(".track-name, [data-track]")
            track_text = (await track_el.inner_text()).strip() if track_el else "Unknown"

            track_code_el = await row.query_selector("[data-track-code]")
            track_code = (
                await track_code_el.get_attribute("data-track-code")
                if track_code_el
                else track_text[:4].upper()
            )

            meetings.append({
                "track": track_text,
                "track_code": track_code,
                "state": state_text,
                "date": date_str,
                "row_element": row,
            })
        except Exception:
            continue

    return meetings


async def get_races_for_meeting(page: Page) -> list[dict]:
    """Returns list of {number, name, element} for races in the currently open meeting."""
    race_tabs = await page.query_selector_all(".race-tab, [data-testid='race-tab'], .race-selector button")
    races = []
    for tab in race_tabs:
        try:
            text = (await tab.inner_text()).strip()
            number_match = re.search(r"\d+", text)
            number = int(number_match.group()) if number_match else 0
            races.append({"number": number, "name": text, "element": tab})
        except Exception:
            continue
    return sorted(races, key=lambda r: r["number"])


# ---------------------------------------------------------------------------
# Worksheet tab scraping
# ---------------------------------------------------------------------------

async def scrape_worksheet(page: Page) -> list[dict]:
    """
    Scrapes the Worksheet tab. Returns raw runner dicts before Pydantic validation.
    """
    await page.click("button:has-text('Worksheet'), [data-tab='worksheet'], .tab-worksheet")
    await page.wait_for_selector(".worksheet-table tbody tr, [data-testid='worksheet-row']", timeout=15000)

    rows = await page.query_selector_all(".worksheet-table tbody tr, [data-testid='worksheet-row']")
    runners = []

    for row in rows:
        try:
            cells = await row.query_selector_all("td")
            if len(cells) < 5:
                continue

            raw: dict = {}

            # --- Runner number and barrier ---
            num_el = await row.query_selector("[data-field='number'], .runner-number")
            raw["number"] = int((await num_el.inner_text()).strip()) if num_el else 0

            barrier_el = await row.query_selector("[data-field='barrier'], .barrier")
            raw["barrier"] = int((await barrier_el.inner_text()).strip()) if barrier_el else None

            # --- Name ---
            name_el = await row.query_selector("[data-field='name'], .horse-name, .runner-name")
            raw["name"] = (await name_el.inner_text()).strip() if name_el else f"Runner {raw['number']}"

            # --- Jockey ---
            jockey_el = await row.query_selector("[data-field='jockey'], .jockey")
            raw["jockey"] = (await jockey_el.inner_text()).strip() if jockey_el else ""

            # --- Weight ---
            wgt_el = await row.query_selector("[data-field='weight'], .weight")
            try:
                raw["weight_carried"] = float((await wgt_el.inner_text()).strip()) if wgt_el else None
            except ValueError:
                raw["weight_carried"] = None

            # --- Age/sex ---
            age_el = await row.query_selector("[data-field='age-sex'], .age-sex")
            raw["age_sex"] = (await age_el.inner_text()).strip() if age_el else None

            # --- LS ratings with colour ---
            ls_ratings: dict = {}
            for ls_num in range(1, 6):
                ls_el = await row.query_selector(
                    f"[data-field='{ls_num}ls'], .ls-{ls_num}, [data-ls='{ls_num}']"
                )
                if ls_el:
                    val_text = (await ls_el.inner_text()).strip()
                    try:
                        val = float(val_text) if val_text and val_text != "-" else None
                    except ValueError:
                        val = None

                    # Detect colour from class attribute
                    class_attr = await ls_el.get_attribute("class") or ""
                    colour = LSColour.NEUTRAL
                    for css_class, lsc in COLOUR_MAP.items():
                        if css_class in class_attr.lower():
                            colour = lsc
                            break

                    ls_ratings[f"{ls_num}ls"] = {"value": val, "colour": colour}
                else:
                    ls_ratings[f"{ls_num}ls"] = {"value": None, "colour": LSColour.NEUTRAL}

            raw["ls_ratings"] = ls_ratings

            # --- Market price ---
            price_el = await row.query_selector("[data-field='price'], .market-price, .price")
            try:
                raw["market_price"] = float((await price_el.inner_text()).strip().replace("$", "")) if price_el else None
            except ValueError:
                raw["market_price"] = None

            # --- Need price ---
            need_el = await row.query_selector("[data-field='need'], .need-price, .need")
            try:
                raw["need_price"] = float((await need_el.inner_text()).strip().replace("$", "")) if need_el else None
            except ValueError:
                raw["need_price"] = None

            # --- Distance delta ---
            dist_el = await row.query_selector("[data-field='dist-delta'], .dist-delta")
            try:
                delta_text = (await dist_el.inner_text()).strip() if dist_el else None
                raw["dist_delta"] = int(delta_text) if delta_text and delta_text not in ("-", "") else None
            except ValueError:
                raw["dist_delta"] = None

            # --- Days since last run ---
            days_el = await row.query_selector("[data-field='days'], .days-last-run")
            try:
                raw["days_since_last_run"] = int((await days_el.inner_text()).strip()) if days_el else None
            except ValueError:
                raw["days_since_last_run"] = None

            # --- Form code ---
            form_el = await row.query_selector("[data-field='form-code'], .form-code")
            raw["form_code"] = (await form_el.inner_text()).strip() if form_el else None

            # --- Speed / base / overall ratings ---
            for field, key in [("speed-rating", "speed_rating"), ("base-rating", "base_rating"), ("overall-rating", "overall_rating")]:
                el = await row.query_selector(f"[data-field='{field}'], .{field}")
                try:
                    raw[key] = float((await el.inner_text()).strip()) if el else None
                except (ValueError, AttributeError):
                    raw[key] = None

            runners.append(raw)

        except Exception as exc:
            print(f"[worksheet] Error parsing row: {exc}")
            continue

    return runners


# ---------------------------------------------------------------------------
# Form history tab scraping
# ---------------------------------------------------------------------------

async def scrape_form(page: Page, runner_names: list[str]) -> dict[str, list[dict]]:
    """
    Scrapes the Form tab. Returns {horse_name: [form_row_dicts, ...]} sorted most-recent first.
    """
    await page.click("button:has-text('Form'), [data-tab='form'], .tab-form")
    await page.wait_for_selector(".form-table, [data-testid='form-table']", timeout=15000)

    form_data: dict[str, list[dict]] = {}
    current_horse: Optional[str] = None

    # Form King shows form history as interleaved rows with horse name headers
    all_rows = await page.query_selector_all(
        ".form-table tr, [data-testid='form-row'], [data-testid='horse-header']"
    )

    for row in all_rows:
        # Check if this is a horse name header row
        class_attr = await row.get_attribute("class") or ""
        is_header = "horse-header" in class_attr or "horse-name-row" in class_attr
        data_role = await row.get_attribute("data-role") or ""
        if data_role == "horse-header":
            is_header = True

        if is_header:
            name_el = await row.query_selector(".horse-name, td:first-child")
            if name_el:
                current_horse = (await name_el.inner_text()).strip()
                if current_horse not in form_data:
                    form_data[current_horse] = []
            continue

        if current_horse is None:
            continue

        cells = await row.query_selector_all("td")
        if len(cells) < 8:
            continue

        try:
            def cell_text(idx: int) -> str:
                return ""  # placeholder — resolved below

            async def get_cell(idx: int) -> str:
                if idx < len(cells):
                    return (await cells[idx].inner_text()).strip()
                return ""

            row_dict: dict = {}

            # Date (col 0)
            date_text = await get_cell(0)
            try:
                row_dict["date"] = datetime.strptime(date_text, "%d/%m/%Y").date().isoformat()
            except ValueError:
                row_dict["date"] = None

            # Track (col 1)
            row_dict["track"] = await get_cell(1)

            # Track condition (col 2 — TC)
            row_dict["track_condition_code"] = await get_cell(2)

            # Distance (col 3)
            dist_text = await get_cell(3)
            try:
                row_dict["distance"] = int(re.sub(r"[^\d]", "", dist_text)) if dist_text else None
            except ValueError:
                row_dict["distance"] = None

            # Class (col 4)
            row_dict["class"] = await get_cell(4)

            # Barrier (col 5)
            try:
                row_dict["barrier"] = int(await get_cell(5))
            except ValueError:
                row_dict["barrier"] = None

            # Finish position (col 6)
            try:
                pos_text = await get_cell(6)
                row_dict["finish_position"] = int(re.sub(r"[^\d]", "", pos_text)) if pos_text else None
            except ValueError:
                row_dict["finish_position"] = None

            # Beaten lengths / margin (col 7)
            try:
                row_dict["beaten_lengths"] = float(await get_cell(7))
            except ValueError:
                row_dict["beaten_lengths"] = None

            # Weight (col 8)
            try:
                row_dict["weight"] = float(await get_cell(8))
            except ValueError:
                row_dict["weight"] = None

            # Sectionals: S-8, 8-4, 4-F (cols 9, 10, 11)
            try:
                row_dict["sectionals"] = {
                    "s8": float(await get_cell(9)) if await get_cell(9) else None,
                    "eight_four": float(await get_cell(10)) if await get_cell(10) else None,
                    "four_f": float(await get_cell(11)) if await get_cell(11) else None,
                }
            except (ValueError, IndexError):
                row_dict["sectionals"] = None

            # Overall rating (OV) — col 12
            try:
                row_dict["overall_rating"] = float(await get_cell(12))
            except (ValueError, IndexError):
                row_dict["overall_rating"] = None

            # SP (col 13)
            try:
                sp_text = await get_cell(13)
                row_dict["starting_price"] = float(sp_text.replace("$", "")) if sp_text else None
            except (ValueError, IndexError):
                row_dict["starting_price"] = None

            # Jockey (col 14)
            try:
                row_dict["jockey"] = await get_cell(14)
            except IndexError:
                row_dict["jockey"] = None

            # Trainer (col 15)
            try:
                row_dict["trainer"] = await get_cell(15)
            except IndexError:
                row_dict["trainer"] = None

            form_data[current_horse].append(row_dict)

        except Exception as exc:
            print(f"[form] Error parsing row for {current_horse}: {exc}")
            continue

    return form_data


# ---------------------------------------------------------------------------
# Speedmap tab scraping
# ---------------------------------------------------------------------------

async def scrape_speedmap(page: Page) -> dict:
    """Scrapes the Speedmap tab and returns a raw speedmap dict."""
    await page.click("button:has-text('Speedmap'), [data-tab='speedmap'], .tab-speedmap")
    await page.wait_for_selector(".speedmap-container, [data-testid='speedmap']", timeout=15000)

    speedmap: dict = {"expected_tempo": "Solid", "runners": {}}

    # Expected tempo label
    try:
        tempo_el = await page.query_selector("[data-testid='tempo'], .tempo-label, .expected-tempo")
        if tempo_el:
            speedmap["expected_tempo"] = (await tempo_el.inner_text()).strip()
    except Exception:
        pass

    # Each horse's speedmap bar
    runner_bars = await page.query_selector_all(
        ".speedmap-runner, [data-testid='speedmap-runner'], .speedmap-bar"
    )
    for bar in runner_bars:
        try:
            name_el = await bar.query_selector(".horse-name, [data-horse]")
            horse_name = (await name_el.inner_text()).strip() if name_el else ""
            if not horse_name:
                horse_name = await bar.get_attribute("data-horse") or ""

            # Lengths from leader — e.g. "-3.7L" or "+2.1L"
            lengths_el = await bar.query_selector("[data-lengths], .lengths-from-leader")
            lengths_text = (await lengths_el.inner_text()).strip() if lengths_el else "0"
            lengths_text = lengths_text.replace("L", "").strip()
            try:
                lengths = float(lengths_text)
            except ValueError:
                lengths = 0.0

            # Role colour
            class_attr = (await bar.get_attribute("class") or "").lower()
            data_role = (await bar.get_attribute("data-role") or "").lower()
            role_str = data_role if data_role else ""
            if not role_str:
                if "leader" in class_attr:
                    role_str = "leader"
                elif "on-pace" in class_attr or "onpace" in class_attr:
                    role_str = "on-pace"
                elif "backmarker" in class_attr or "back-marker" in class_attr:
                    role_str = "backmarker"
                else:
                    role_str = "midfield"

            role = SpeedmapRole(role_str) if role_str in SpeedmapRole._value2member_map_ else SpeedmapRole.MIDFIELD

            speedmap["runners"][horse_name] = {
                "lengths_from_leader": lengths,
                "role": role.value,
            }
        except Exception as exc:
            print(f"[speedmap] Error parsing bar: {exc}")
            continue

    return speedmap


# ---------------------------------------------------------------------------
# Race metadata helpers
# ---------------------------------------------------------------------------

async def scrape_race_meta(page: Page) -> dict:
    """Scrapes race metadata (number, name, class, distance, going, time) from the header."""
    meta: dict = {}
    try:
        header_el = await page.query_selector(".race-header, [data-testid='race-header']")
        if not header_el:
            return meta

        # Race number
        num_el = await header_el.query_selector("[data-field='race-number'], .race-number")
        if num_el:
            num_text = (await num_el.inner_text()).strip()
            match = re.search(r"\d+", num_text)
            meta["number"] = int(match.group()) if match else 0

        # Race name
        name_el = await header_el.query_selector("[data-field='race-name'], .race-name")
        meta["name"] = (await name_el.inner_text()).strip() if name_el else ""

        # Distance
        dist_el = await header_el.query_selector("[data-field='distance'], .distance")
        if dist_el:
            dist_text = (await dist_el.inner_text()).strip()
            match = re.search(r"\d+", dist_text)
            meta["distance"] = int(match.group()) if match else 1200

        # Going
        going_el = await header_el.query_selector("[data-field='going'], .going, .track-condition")
        meta["going"] = (await going_el.inner_text()).strip() if going_el else "Good4"

        # Class
        class_el = await header_el.query_selector("[data-field='class'], .race-class")
        meta["class"] = (await class_el.inner_text()).strip() if class_el else ""

        # Time
        time_el = await header_el.query_selector("[data-field='time'], .race-time")
        meta["time"] = (await time_el.inner_text()).strip() if time_el else None

    except Exception as exc:
        print(f"[meta] Error scraping race metadata: {exc}")

    return meta


# ---------------------------------------------------------------------------
# Assemble into RaceCard
# ---------------------------------------------------------------------------

def build_race_card(
    meeting_dict: dict,
    race_meta: dict,
    worksheet_rows: list[dict],
    form_data: dict[str, list[dict]],
    speedmap_raw: dict,
) -> RaceCard:
    """Combines raw scraped dicts into a validated RaceCard."""
    meeting = Meeting(
        date=date.fromisoformat(meeting_dict["date"]),
        track=meeting_dict["track"],
        track_code=meeting_dict["track_code"],
        state=meeting_dict["state"],
    )

    race = Race(
        number=race_meta.get("number", 0),
        name=race_meta.get("name", ""),
        **{"class": race_meta.get("class", "")},
        distance=race_meta.get("distance", 1200),
        going=race_meta.get("going", "Good4"),
        time=race_meta.get("time"),
    )

    # Build speedmap
    speedmap_runners = {
        name: SpeedmapRunner(
            lengths_from_leader=data["lengths_from_leader"],
            role=SpeedmapRole(data["role"]),
        )
        for name, data in speedmap_raw.get("runners", {}).items()
    }
    speedmap = Speedmap(
        expected_tempo=speedmap_raw.get("expected_tempo", "Solid"),
        runners=speedmap_runners,
    )

    runners = []
    for raw in worksheet_rows:
        horse_name = raw.get("name", "")

        # Build LSRatings
        ls_raw = raw.get("ls_ratings", {})
        ls_entries: dict = {}
        for key, data in ls_raw.items():
            ls_entries[key] = LSRatingEntry(
                value=data.get("value"),
                colour=LSColour(data.get("colour", "neutral")) if isinstance(data.get("colour"), str) else data.get("colour", LSColour.NEUTRAL),
            )
        ls_ratings = LSRatings(**ls_entries)

        # Build form history — form_data may use slightly different name casing
        form_rows_raw = form_data.get(horse_name, [])
        # Try case-insensitive match
        if not form_rows_raw:
            for name, rows in form_data.items():
                if name.lower() == horse_name.lower():
                    form_rows_raw = rows
                    break

        form_history = []
        for i, row in enumerate(form_rows_raw[:5]):  # max 5 for LS matching
            fh = FormHistoryRow(
                ls_position=i + 1,
                date=row.get("date"),
                track=row.get("track"),
                distance=row.get("distance"),
                track_condition_code=row.get("track_condition_code", "Unknown"),
                **{"class": row.get("class")},
                barrier=row.get("barrier"),
                finish_position=row.get("finish_position"),
                beaten_lengths=row.get("beaten_lengths"),
                weight=row.get("weight"),
                sectionals=Sectionals(**row["sectionals"]) if row.get("sectionals") else None,
                overall_rating=row.get("overall_rating"),
                starting_price=row.get("starting_price"),
                jockey=row.get("jockey"),
                trainer=row.get("trainer"),
            )
            form_history.append(fh)

        runner = Runner(
            number=raw.get("number", 0),
            barrier=raw.get("barrier"),
            name=horse_name,
            jockey=raw.get("jockey", ""),
            age_sex=raw.get("age_sex"),
            weight_carried=raw.get("weight_carried"),
            ls_ratings=ls_ratings,
            speed_rating=raw.get("speed_rating"),
            base_rating=raw.get("base_rating"),
            overall_rating=raw.get("overall_rating"),
            form_code=raw.get("form_code"),
            market_price=raw.get("market_price"),
            need_price=raw.get("need_price"),
            dist_delta=raw.get("dist_delta"),
            days_since_last_run=raw.get("days_since_last_run"),
            track_record=raw.get("track_record"),
            form_history=form_history,
        )
        runners.append(runner)

    return RaceCard(
        scrape_id=str(uuid4()),
        scraped_at=datetime.utcnow(),
        meeting=meeting,
        race=race,
        speedmap=speedmap,
        runners=runners,
    )


# ---------------------------------------------------------------------------
# Main scrape entry point
# ---------------------------------------------------------------------------

async def scrape_meeting(
    meeting_dict: dict,
    page: Page,
    save: bool = True,
) -> list[RaceCard]:
    """
    Scrapes all races for a single meeting.
    Returns list of validated RaceCard objects and optionally saves JSON files.
    """
    race_cards: list[RaceCard] = []

    # Click into the meeting
    row_el = meeting_dict.get("row_element")
    if row_el:
        await row_el.click()
        await page.wait_for_selector(".race-tab, [data-testid='race-tab']", timeout=10000)

    races = await get_races_for_meeting(page)

    for race_info in races:
        try:
            race_el = race_info.get("element")
            if race_el:
                await race_el.click()
                await page.wait_for_timeout(1000)

            race_meta = await scrape_race_meta(page)
            if not race_meta.get("number"):
                race_meta["number"] = race_info["number"]

            worksheet_rows = await scrape_worksheet(page)
            runner_names = [r.get("name", "") for r in worksheet_rows]

            form_data = await scrape_form(page, runner_names)
            speedmap_raw = await scrape_speedmap(page)

            card = build_race_card(
                meeting_dict=meeting_dict,
                race_meta=race_meta,
                worksheet_rows=worksheet_rows,
                form_data=form_data,
                speedmap_raw=speedmap_raw,
            )
            race_cards.append(card)

            if save:
                out_path = DATA_DIR / f"{card.race_id}.json"
                out_path.write_text(card.model_dump_json(indent=2, by_alias=True))
                print(f"[saved] {out_path}")

        except Exception as exc:
            print(f"[scrape_meeting] Error scraping race {race_info.get('number', '?')}: {exc}")
            continue

    return race_cards


async def scrape_today(
    states: list[str] | None = None,
    target_date: date | None = None,
    headless: bool = True,
) -> list[RaceCard]:
    """
    Main entry point. Logs in, iterates meetings, scrapes all races.
    Returns all RaceCard objects for the day.
    """
    if not FORMKING_EMAIL or not FORMKING_PASSWORD:
        raise RuntimeError("FORMKING_EMAIL and FORMKING_PASSWORD must be set in .env")

    states = states or ["VIC", "NSW", "QLD", "SA"]
    target_date = target_date or date.today()

    all_cards: list[RaceCard] = []

    async with async_playwright() as pw:
        browser: Browser = await pw.chromium.launch(headless=headless)
        context: BrowserContext = await browser.new_context(viewport={"width": 1400, "height": 900})
        page: Page = await context.new_page()

        try:
            await login(page)
            meetings = await get_meetings(page, states, target_date)
            print(f"[scraper] Found {len(meetings)} meeting(s) for {target_date}")

            for m in meetings:
                print(f"[scraper] Scraping {m['track']} ({m['state']})")
                cards = await scrape_meeting(m, page)
                all_cards.extend(cards)

        finally:
            await browser.close()

    return all_cards


# ---------------------------------------------------------------------------
# CLI convenience
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import asyncio
    import sys

    states_arg = sys.argv[1].split(",") if len(sys.argv) > 1 else None
    asyncio.run(scrape_today(states=states_arg))
