"""ClimateWise: interactive precipitation exploration.

BEGINNER'S GUIDE
----------------
app.py controls the web interface and coordinates the analysis. The companion
climate.py module contains the data retrieval and scientific processing routines.
Run from the project directory with: streamlit run app.py
Install the dependencies listed in the project's requirements file first.

Reading Python: # introduces a comment; indentation groups related instructions;
def defines a reusable function; if checks a condition; for repeats instructions.
Values in quotes are text, and f-strings insert values into displayed messages.
Comments explain the workflow and do not change the calculations.

Documentation:
https://docs.streamlit.io/
https://python-visualization.github.io/folium/latest/
https://pandas.pydata.org/docs/
https://www.climatologylab.org/terraclimate.html
"""
# 1. IMPORT REQUIRED LIBRARIES
# A library is a collection of ready-made programming tools.
# Counter counts repeated search labels; unicodedata helps normalize place names.
from collections import Counter
from unicodedata import combining, name as character_name, normalize

# Folium creates interactive maps; pandas organizes numerical data into tables.
# Streamlit creates the web interface; GeoNames supplies city and country names.
# streamlit_folium connects map interactions to the Python application.
import folium
import pandas as pd
import streamlit as st
from geonamescache import GeonamesCache
from streamlit_folium import st_folium

# climate.py is the companion scientific processing module. This file manages
# the interface and calls that module to retrieve data, calculate results,
# create charts and prepare downloadable files.
from climate import TerraClimateError, build_results, export_zip, fetch_historical, fetch_point, make_charts, scenario_path

# Latitude limit for the OpenStreetMap Web Mercator tiles.
MAP_LATITUDE_LIMIT = 85.0511287798

# 2. PAGE CONFIGURATION AND INTRODUCTION
# st is the short name for Streamlit. Its functions display interface elements.
# The wide layout provides more horizontal space for maps and charts.
st.set_page_config(page_title="ClimateWise", page_icon="🌦️", layout="wide")

st.title("ClimateWise")
st.markdown("Developed by **[Mohammad Shaito, PhD](https://sites.google.com/view/mohammad-shaito/)**")
st.markdown(
    "Explore monthly and annual precipitation at a land location using "
    "TerraClimate historical data and warming scenarios."
)
st.caption(
    "Original notebook by Qianjin Zheng and Adnan Rajib, Hydrology and "
    "Hydroinformatics Innovation (H2I) Lab, University of Texas at Arlington."
)

# Show a sidebar-opening hint on small touchscreens only.
# HTML defines the message; CSS controls its appearance and visibility.
# The media query checks screen width and touch-style input capabilities.
st.html("""
    <style>
        .climatewise-mobile-sidebar-hint { display: none; }
        @media (max-width: 768px) and (hover: none) and (pointer: coarse) {
            .climatewise-mobile-sidebar-hint {
                display: block;
                margin: 0;
                padding: 0.5rem 0.75rem;
                border: 1px solid currentColor;
                border-radius: 0.5rem;
            }
        }
    </style>
    <p class="climatewise-mobile-sidebar-hint">
        Tap the double arrow (<strong>»</strong>) in the upper-left corner to open
        <strong>Analysis settings</strong>.
    </p>
""")

# An expander is a collapsible panel. Keep explanatory text available without
# taking up permanent space on the main page.
with st.expander("About ClimateWise"):
    st.markdown(
        "ClimateWise helps you explore historical precipitation and compare it with a "
        "warming scenario at a selected land location. The analysis uses one "
        "[TerraClimate](https://www.climatologylab.org/terraclimate.html) grid cell. "
        "Searching by country takes you to a starting point that you can move on the map."
    )
    st.markdown(
        "Choose your location and adjust **Analysis settings**, then select **Run analysis**. "
        "You can view monthly and annual charts and summary statistics, and download the "
        "plots and data. Scenario comparison years align the scenario with the same "
        "historical calendar months and years."
    )


# 3. DATA RETRIEVAL CACHE
# A cache temporarily stores previous results to avoid repeated remote requests.
# ttl is the lifetime in seconds (86400 = 24 hours); max_entries limits storage.
# The decorator (line beginning with @) applies caching to the function below.
@st.cache_data(ttl=86400, max_entries=1024, show_spinner=False)
def cached_point(path, latitude, longitude, start, end):
    return fetch_point(path, latitude, longitude, start, end)


# 4. ANALYSIS SETTINGS
# The sidebar holds the scientific parameters selected by the user.
# Historical years control the trend plots. Scenario years are historical
# reference years, not predicted future calendar dates.
with st.sidebar:
    st.header("Analysis settings")
    historical_years = st.slider(
        "Historical years", 1950, 2025, (1991, 2020),
        help="Choose the years shown in the historical precipitation charts and trend lines.",
    )
    # Select a warming level in degrees Celsius, not a precipitation increment.
    warming = st.radio(
        "Warming scenario", (2, 3), horizontal=True, format_func=lambda n: f"+{n} °C",
        help="Choose the warming level used to compare scenario precipitation with historical precipitation.",
    )
    scenario_years = st.slider(
        "Scenario comparison years", 1950, 2025, (2015, 2020),
        help="Choose the historical calendar years used to align both series in the comparison charts.",
    )
    st.caption("Scenario comparison years are historical reference years.")


# 5. LOCATION SELECTION HELPERS
# Streamlit reruns this script after interactions. Session state is a dictionary-
# like store that retains values between reruns for the current user session.
# A callback is a function called when a user changes an interface element.
def select_map_point():
    click = st.session_state.get("location_map", {}).get("last_clicked")
    if click:
        st.session_state.latitude = round(click["lat"], 5)
        # Wrap longitude into the conventional interval [-180, 180).
        st.session_state.longitude = round((click["lng"] + 180) % 360 - 180, 5)


# Normalize text for matching: ignore letter case and remove accent marks.
# For example, accented Latin place names can match unaccented search text.
def search_key(name):
    decomposed = normalize("NFKD", name.casefold())
    return "".join(character for character in decomposed if not combining(character)).strip()


# Build the place-name index once and reuse it across reruns.
# The index contains searchable names, display labels, coordinates and zoom levels.
@st.cache_resource(show_spinner="Loading place names…")
def place_index():
    geonames = GeonamesCache(min_city_population=500)
    countries = geonames.get_countries()
    states = geonames.get_us_states()
    country_points = {}
    places = []
    # Visit larger cities first. For each country, prefer a matching capital;
    # otherwise retain the first (largest indexed) city as a starting point.
    for city in sorted(geonames.get_cities().values(), key=lambda item: item["population"], reverse=True):
        code = city["countrycode"]
        country = countries.get(code)
        if country is None:
            continue
        name = search_key(city["name"])
        coordinates = (city["latitude"], city["longitude"])
        is_capital = search_key(country["capital"]) == name
        if code not in country_points or (is_capital and not country_points[code][0]):
            country_points[code] = (is_capital, city["name"], coordinates)
        # Include state names for US cities to help distinguish similar names.
        # Zoom 10 is a closer city view; zoom 5 below is a broader country view.
        region = states.get(city["admin1code"], {}).get("name", "") if code == "US" else ""
        label = ", ".join(part for part in (city["name"], region, country["name"]) if part)
        places.append((name, label, coordinates, 10))
    # Country selection represents a starting location, not a country-wide average.
    for code, (_, city_name, coordinates) in country_points.items():
        name = countries[code]["name"]
        places.append((search_key(name), f"{name} (country, near {city_name})", coordinates, 5))
    return tuple(places)


# Transfer the chosen search result into the shared coordinate fields and
# request an appropriate map zoom on the next render.
def select_search_result(key, matches):
    index = st.session_state[key]
    if index is not None:
        _, _, (latitude, longitude), zoom = matches[index]
        st.session_state.latitude = round(latitude, 5)
        st.session_state.longitude = round(longitude, 5)
        st.session_state.place_search_zoom = zoom


# 6. LOCATION SELECTION INTERFACE
# Users may search by name, click the map, type coordinates or use geolocation.
# setdefault supplies the initial coordinates only if none have been stored.
st.subheader("Select a location")
st.write(
    "Search for a city or country by its English name, click a point on land, "
    "enter coordinates, or use your current location."
)
st.session_state.setdefault("latitude", 32.9126)
st.session_state.setdefault("longitude", -96.6389)

# 7. OPTIONAL BROWSER GEOLOCATION
# This custom component uses HTML for the button, CSS for its styling and
# JavaScript for the browser's location service. Python receives the coordinates
# through the component trigger. Location availability depends on permissions.
# The JavaScript timeout is 8000 milliseconds (8 seconds); maximumAge allows
# a cached browser position up to 60000 milliseconds (1 minute) old.
# Automatic location is attempted only initially and if permission is granted.
locate = st.components.v2.component(
    "climatewise_location",
    html='<button type="button">Use my location</button> <span role="status"></span>',
    css="""
        button {
            padding: 0.4rem 0.75rem;
            border-radius: 0.5rem;
            background: var(--st-background-color);
            color: var(--st-text-color);
            border: 1px solid var(--st-border-color);
            cursor: pointer;
        }
    """,
    js="""
        export default function ({ parentElement, data, setTriggerValue }) {
            const button = parentElement.querySelector("button");
            const status = parentElement.querySelector("[role=status]");
            function locate() {
                if (!navigator.geolocation) {
                    status.textContent = "Location is unavailable. Select a point on the map.";
                    return;
                }
                button.disabled = true;
                status.textContent = "Finding your location…";
                navigator.geolocation.getCurrentPosition(
                    ({ coords }) => {
                        button.disabled = false;
                        status.textContent = "";
                        setTriggerValue("position", [coords.latitude, coords.longitude]);
                    },
                    () => {
                        button.disabled = false;
                        status.textContent = "Location unavailable or permission denied. Select a point on the map.";
                    },
                    { timeout: 8000, maximumAge: 60000 }
                );
            }
            button.onclick = locate;
            if (data.tryAutomatically && navigator.permissions) {
                navigator.permissions.query({ name: "geolocation" }).then(({ state }) => {
                    if (state === "granted" && button.isConnected && !button.disabled) locate();
                }).catch(() => {});
            }
        }
    """,
)
# Render the component and accept coordinates returned by the browser.
# The initialization flag prevents automatic location requests on every rerun.
location = locate(
    key="browser_location", data={"tryAutomatically": not st.session_state.get("location_initialized")},
    on_position_change=lambda: None,
)
st.session_state.location_initialized = True
if location.position is not None:
    st.session_state.latitude, st.session_state.longitude = (
        round(value, 5) for value in location.position
    )

# 8. CITY AND COUNTRY SEARCH
# Normalize the search text, reject non-Latin letters, and require at least two
# characters. The Latin-letter check is not a full English-language detector.
query = search_key(st.text_input("Find a city or country", placeholder="Houston or Lebanon"))
if any(character.isalpha() and not character_name(character, "").startswith("LATIN ") for character in query):
    st.info("Please enter the place name in English, for example Lebanon or Beirut. You can also click the map or enter coordinates.")
elif query and len(query) < 2:
    st.caption("Enter at least two characters to search.")
elif query:
    # Match the beginning of place names; prioritize exact matches and countries
    # among equally ranked names. Keep at least all exact matches in the limit.
    matches = [place for place in place_index() if place[0].startswith(query)]
    matches.sort(key=lambda place: (place[0] != query, place[3] != 5))
    exact_count = sum(place[0] == query for place in matches)
    matches = list(dict.fromkeys(matches[:max(20, exact_count)]))
    if matches:
        # Add coordinates when two results have identical display labels.
        label_counts = Counter(place[1] for place in matches)
        labels = []
        for _, label, (latitude, longitude), _ in matches:
            if label_counts[label] > 1:
                label = f"{label} ({latitude:.5f}, {longitude:.5f})"
            labels.append(label)
        result_key = f"place_search_result:{query}"
        st.selectbox(
            "Choose a matching place", range(len(matches)), index=None,
            format_func=labels.__getitem__, key=result_key,
            on_change=select_search_result, args=(result_key, matches),
        )
    else:
        st.info("No city or country matched your search. Check the English spelling, click the map, or enter coordinates.")

# 9. INTERACTIVE MAP AND SELECTED LOCATION PIN
# Web Mercator, the map projection used by these tiles, cannot display the poles.
# This display limit is separate from the permitted numerical latitude range.
selected = (st.session_state.latitude, st.session_state.longitude)
can_show_marker = abs(selected[0]) <= MAP_LATITUDE_LIMIT
location_map = folium.Map(location=[32.9126, -96.6389], zoom_start=4,
                          max_bounds=True, control_scale=True)
# A feature group holds the selected marker separately from the base map.
# The group is supplied to streamlit_folium for updating the selected location.
marker_layer = folium.FeatureGroup()
if can_show_marker:
    # SVG (Scalable Vector Graphics) draws the blue pin directly in the browser.
    # It avoids relying on external marker images or icon fonts.
    # The path draws the pin outline; the circle draws its white center.
    # Colors use hexadecimal RGB notation (blue #1565C0, white #FFFFFF).
    pin_svg = """
        <svg xmlns="http://www.w3.org/2000/svg" width="30" height="40"
             viewBox="0 0 30 40" style="display:block" aria-hidden="true">
            <path d="M15 39 C12 34 1 22 1 15 A14 14 0 1 1 29 15
                     C29 22 18 34 15 39 Z"
                  fill="#1565C0" stroke="#FFFFFF" stroke-width="2"
                  stroke-linejoin="round"/>
            <circle cx="15" cy="15" r="5" fill="#FFFFFF"/>
        </svg>
    """
    # DivIcon embeds the SVG in the map marker. Size is in pixels; the anchor
    # places the pointed tip at the selected geographic coordinates.
    # The tooltip displays latitude and longitude to five decimal places.
    folium.Marker(
        location=selected,
        icon=folium.DivIcon(
            html=pin_svg,
            icon_size=(30, 40),
            icon_anchor=(15, 39),
            class_name="climatewise-map-pin",
        ),
        tooltip=f"Selected point ({selected[0]:.5f}, {selected[1]:.5f})",
    ).add_to(marker_layer)
# Display the interactive map, recenter it on the selection when possible,
# and return map clicks to the callback. pop consumes a pending search zoom.
st_folium(
    location_map, key="location_map", height=390, width=None,
    center=selected if can_show_marker else None,
    zoom=st.session_state.pop("place_search_zoom", None),
    feature_group_to_add=marker_layer, returned_objects=["last_clicked"],
    on_change=select_map_point,
)

# 10. MANUAL COORDINATES AND BASIC VALIDATION
# Latitude is north/south; longitude is east/west, in decimal degrees.
# Shared widget keys connect the numeric fields to the stored map selection.
# Save the current settings together so results can later be checked for staleness.
left, right = st.columns(2)
latitude = left.number_input("Latitude (°)", -90.0, 90.0, format="%.5f", key="latitude")
longitude = right.number_input("Longitude (°)", -180.0, 180.0, format="%.5f", key="longitude")
st.caption("Enter latitude from −90 to 90 and longitude from −180 to 180. Use negative values for south and west.")
settings = (latitude, longitude, historical_years, scenario_years, warming)

# Disable analysis at the North Pole, which is over the Arctic Ocean.
# Other locations are checked for available data during retrieval.
at_north_pole = latitude == 90.0
if at_north_pole:
    st.warning("Latitude 90° N is the North Pole, over the Arctic Ocean. Please select a point on land.")
elif not can_show_marker:
    st.caption("The selected latitude is outside the map display. Analysis is available where TerraClimate has data.")

# 11. RUN PRECIPITATION ANALYSIS
# Data retrieval starts only when the user presses the button.
# Retrieve the historical interval covering both requested year ranges.
if st.button("Run analysis", type="primary", disabled=at_north_pole):
    progress = st.progress(0.0, text="Retrieving historical precipitation…")
    start, end = scenario_years
    first = min(historical_years[0], start)
    last = max(historical_years[1], end)
    try:
        # If the aggregate historical dataset is unavailable, report progress
        # while the companion module retrieves individual annual datasets.
        def show_historical_fallback(year):
            progress.progress(
                0.5 * (year - first) / (last - first + 1),
                text=f"Historical aggregate unavailable. Retrieving annual data for {year}…",
            )

        # Retrieve historical precipitation at the selected grid cell.
        # isna() identifies missing values; all() checks whether all are missing.
        historical = fetch_historical(
            cached_point, latitude, longitude, first, last, show_historical_fallback
        )
        if historical.isna().all():
            raise ValueError("No TerraClimate precipitation data is available at this location. Please select another point on land.")
        # Retrieve the warming scenario one reference year at a time.
        # The range includes the final year by using end + 1.
        scenario_parts = []
        years = range(start, end + 1)
        for index, year in enumerate(years, start=1):
            progress.progress(
                0.5 + 0.5 * index / len(years),
                text=f"Retrieving +{warming} °C data for {year}…",
            )
            scenario_parts.append(cached_point(scenario_path(warming, year), latitude, longitude, year, year))
        # Combine the yearly scenario data into a single series.
        scenario = pd.concat(scenario_parts)
        if scenario.isna().all():
            raise ValueError(f"No +{warming} °C precipitation is available at this grid cell for the selected years.")
        # Delegate scientific calculations and plotting to climate.py.
        # Save the completed settings, result tables and ZIP archive in session
        # state so they remain available after subsequent interface interactions.
        frames = build_results(historical, scenario, historical_years, warming)
        figures = list(make_charts(frames, latitude, longitude, warming))
        archive = export_zip(frames, figures, historical_years, scenario_years, warming)
        st.session_state.analysis = (settings, frames, archive)
    # Handle expected retrieval errors without discarding the user's selections.
    # Technical details are available in a collapsible panel for troubleshooting.
    except TerraClimateError as error:
        st.error("ClimateWise could not retrieve data from TerraClimate. Your selections are still in place. Click Run analysis to try again.")
        with st.expander("Technical details"):
            st.text(str(error))
    except ValueError as error:
        st.error(str(error))
    # Remove the progress indicator whether the analysis succeeds or fails.
    finally:
        progress.empty()

# 12. DISPLAY THE LAST SUCCESSFUL RESULTS
# Keep earlier results visible if settings change, but explicitly warn the user
# that a new analysis is needed. Label results with their original settings.
analysis = st.session_state.get("analysis")
if analysis and analysis[0] != settings:
    st.info("Run the analysis to update the results for your new selection.")
if analysis:
    completed_settings, frames, archive = analysis
    result_lat, result_lon, past_years, comparison_years, result_warming = completed_settings
    st.subheader("Last successful precipitation results")
    st.caption(
        f"Coordinates {result_lat:.5f}, {result_lon:.5f} · "
        f"Historical years {past_years[0]} to {past_years[1]} · "
        f"+{result_warming} °C comparison years {comparison_years[0]} to {comparison_years[1]}"
    )
    # Missing months are flagged. The application reports that annual totals
    # require all twelve months; the calculation itself is in climate.py.
    if any(frame.isna().any().any() for frame in frames):
        st.warning("Some months are missing. Annual totals require all 12 months.")
    # Separate historical and scenario plots into tabs for easier navigation.
    historical_tab, scenario_tab = st.tabs(["Historical trends", f"+{result_warming} °C comparison"])
    figures = list(make_charts(frames, result_lat, result_lon, result_warming))
    for tab, tab_figures in zip((historical_tab, scenario_tab), (figures[:2], figures[2:])):
        with tab:
            for figure in tab_figures:
                st.pyplot(figure)
    # Summarize the comparison tables: count, mean, standard deviation,
    # minimum and maximum. Round displayed statistics to two decimal places.
    with scenario_tab:
        for heading, frame in zip(("Monthly statistics (mm/month)", "Annual statistics (mm/year)"), frames[2:]):
            st.subheader(heading)
            st.dataframe(frame.agg(["count", "mean", "std", "min", "max"]).round(2))
    # Offer the previously generated ZIP archive containing CSV data and plots.
    # on_click="ignore" avoids a rerun solely for downloading the archive.
    st.download_button("Download four CSVs and plots PDF", archive,
                       "Climate_results.zip", mime="application/zip", on_click="ignore")

# 13. DATA SOURCES AND SCIENTIFIC REFERENCES
# Keep attribution and links visible to support transparency and reproducibility.
st.markdown(
    "Data and methods: [TerraClimate](https://www.climatologylab.org/terraclimate.html) · "
    "[Abatzoglou et al. (2018)](https://doi.org/10.1038/sdata.2017.191) · "
    "[Qin et al. (2020)](https://doi.org/10.1038/s41558-020-0746-8)"
)
st.caption("City and country search uses [GeoNames](https://www.geonames.org/).")
