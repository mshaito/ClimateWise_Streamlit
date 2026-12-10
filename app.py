"""Streamlit entry point for ClimateWise."""
import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from climate import TerraClimateError, build_results, export_zip, fetch_historical, fetch_point, make_charts, scenario_path

# Latitude limit for the OpenStreetMap Web Mercator tiles.
MAP_LATITUDE_LIMIT = 85.0511287798

st.set_page_config(page_title="ClimateWise", page_icon="🌦️", layout="wide")

st.title("ClimateWise")
st.markdown(
    "Explore monthly and annual precipitation at a land location using "
    "TerraClimate historical data and warming scenarios."
)
st.caption(
    "Original notebook by Qianjin Zheng and Adnan Rajib, Hydrology and "
    "Hydroinformatics Innovation (H2I) Lab, University of Texas at Arlington."
)


@st.cache_data(ttl=86400, max_entries=1024, show_spinner=False)
def cached_point(path, latitude, longitude, start, end):
    return fetch_point(path, latitude, longitude, start, end)


with st.sidebar:
    st.header("Analysis settings")
    historical_years = st.slider("Historical years", 1950, 2025, (1991, 2020))
    warming = st.radio("Warming scenario", (2, 3), horizontal=True, format_func=lambda n: f"+{n} °C")
    scenario_years = st.slider("Scenario comparison years", 1950, 2025, (2015, 2020))
    st.caption("Scenario years use the historical calendar as the comparison baseline.")


def select_map_point():
    click = st.session_state.get("location_map", {}).get("last_clicked")
    if click:
        st.session_state.latitude = round(click["lat"], 5)
        st.session_state.longitude = round((click["lng"] + 180) % 360 - 180, 5)


st.subheader("Select a location")
st.write("Click a land location on the map, enter coordinates, or use your current location.")
st.session_state.setdefault("latitude", 32.9126)
st.session_state.setdefault("longitude", -96.6389)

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
location = locate(
    key="browser_location", data={"tryAutomatically": not st.session_state.get("location_initialized")},
    on_position_change=lambda: None,
)
st.session_state.location_initialized = True
if location.position is not None:
    st.session_state.latitude, st.session_state.longitude = (
        round(value, 5) for value in location.position
    )

selected = (st.session_state.latitude, st.session_state.longitude)
can_show_marker = abs(selected[0]) <= MAP_LATITUDE_LIMIT
location_map = folium.Map(location=[32.9126, -96.6389], zoom_start=4,
                          max_bounds=True, control_scale=True)
marker_layer = folium.FeatureGroup()
if can_show_marker:
    folium.Marker(selected, tooltip=f"Selected point ({selected[0]:.5f}, {selected[1]:.5f})").add_to(marker_layer)
st_folium(
    location_map, key="location_map", height=390, width=None,
    center=selected if can_show_marker else None,
    feature_group_to_add=marker_layer, returned_objects=["last_clicked"],
    on_change=select_map_point,
)

left, right = st.columns(2)
latitude = left.number_input("Latitude (°)", -90.0, 90.0, format="%.5f", key="latitude")
longitude = right.number_input("Longitude (°)", -180.0, 180.0, format="%.5f", key="longitude")
st.caption("Enter latitude from −90 to 90 and longitude from −180 to 180. Use negative values for south and west.")
settings = (latitude, longitude, historical_years, scenario_years, warming)

at_north_pole = latitude == 90.0
if at_north_pole:
    st.warning("Latitude 90° N is the North Pole, over the Arctic Ocean. Please select a point on land.")
elif not can_show_marker:
    st.caption("The selected latitude is outside the map display. Analysis is available where TerraClimate has data.")

if st.button("Run analysis", type="primary", disabled=at_north_pole):
    progress = st.progress(0.0, text="Retrieving historical precipitation…")
    start, end = scenario_years
    first = min(historical_years[0], start)
    last = max(historical_years[1], end)
    try:
        def show_historical_fallback(year):
            progress.progress(
                0.5 * (year - first) / (last - first + 1),
                text=f"Historical aggregate unavailable. Retrieving annual data for {year}…",
            )

        historical = fetch_historical(
            cached_point, latitude, longitude, first, last, show_historical_fallback
        )
        if historical.isna().all():
            raise ValueError("No TerraClimate precipitation data is available at this location. Please select another point on land.")
        scenario_parts = []
        years = range(start, end + 1)
        for index, year in enumerate(years, start=1):
            progress.progress(
                0.5 + 0.5 * index / len(years),
                text=f"Retrieving +{warming} °C data for {year}…",
            )
            scenario_parts.append(cached_point(scenario_path(warming, year), latitude, longitude, year, year))
        scenario = pd.concat(scenario_parts)
        if scenario.isna().all():
            raise ValueError(f"No +{warming} °C precipitation is available at this grid cell for the selected years.")
        frames = build_results(historical, scenario, historical_years, warming)
        figures = list(make_charts(frames, latitude, longitude, warming))
        archive = export_zip(frames, figures, historical_years, scenario_years, warming)
        st.session_state.analysis = (settings, frames, archive)
    except TerraClimateError as error:
        st.error("ClimateWise could not retrieve data from TerraClimate. Your selections are still in place. Click Run analysis to try again.")
        with st.expander("Technical details"):
            st.text(str(error))
    except ValueError as error:
        st.error(str(error))
    finally:
        progress.empty()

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
    if any(frame.isna().any().any() for frame in frames):
        st.warning("Some months are missing. Annual totals require all 12 months.")
    historical_tab, scenario_tab = st.tabs(["Historical trends", f"+{result_warming} °C comparison"])
    figures = list(make_charts(frames, result_lat, result_lon, result_warming))
    for tab, tab_figures in zip((historical_tab, scenario_tab), (figures[:2], figures[2:])):
        with tab:
            for figure in tab_figures:
                st.pyplot(figure)
    with scenario_tab:
        for heading, frame in zip(("Monthly statistics (mm/month)", "Annual statistics (mm/year)"), frames[2:]):
            st.subheader(heading)
            st.dataframe(frame.agg(["count", "mean", "std", "min", "max"]).round(2))
    st.download_button("Download four CSVs and plots PDF", archive,
                       "Climate_results.zip", mime="application/zip", on_click="ignore")

st.markdown(
    "Data and methods: [TerraClimate](https://www.climatologylab.org/terraclimate.html) · "
    "[Abatzoglou et al. (2018)](https://doi.org/10.1038/sdata.2017.191) · "
    "[Qin et al. (2020)](https://doi.org/10.1038/s41558-020-0746-8)"
)
