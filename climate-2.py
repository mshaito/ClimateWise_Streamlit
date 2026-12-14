"""TerraClimate point extraction, precipitation summaries, and exports."""
# HOW TO READ THIS FILE
# app.py manages the interface; this module retrieves and processes the data.
# A function (def) is a reusable operation. Its arguments are inputs, and
# return supplies its output. Indentation groups instructions together.
# Lines beginning with # are explanations, not executable instructions.
# A Series is a labeled column; a DataFrame is a table of labeled columns.
# NaN means missing numerical data, not zero precipitation.

# 1. LIBRARIES
# BytesIO stores binary files in memory; StringIO treats text like a file.
from io import BytesIO, StringIO
# sleep pauses briefly before retrying a failed network request.
from time import sleep
# ZIP utilities package the downloadable files into one compressed archive.
from zipfile import ZIP_DEFLATED, ZipFile

# NumPy handles numerical arrays and checks whether values are finite.
import numpy as np
# pandas manages monthly time series, tables and annual summaries.
import pandas as pd
# requests communicates with the remote TerraClimate server over HTTPS.
import requests
# Matplotlib creates figures and combines them into a multipage PDF.
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.figure import Figure
from matplotlib.ticker import MaxNLocator
# SciPy fits a straight line to historical precipitation values.
from scipy.stats import linregress

# 2. DATA SOURCE AND SHARED LABELS
# NCSS is the NetCDF Subset Service: request one point and time range
# rather than downloading an entire global gridded dataset.
# ppt is the TerraClimate precipitation variable.
# HISTORICAL identifies the combined historical dataset; PAST labels outputs.
NCSS = "https://thredds.northwestknowledge.net/thredds/ncss/grid"
HISTORICAL = "agg_terraclimate_ppt_1950_CurrentYear_GLOBE.nc"
PAST = "Historical precipitation"


# 3. DATASET PATHS AND HISTORICAL FALLBACK
# Construct the server file path for a single historical year.
# An f-string inserts a variable (here, year) into a text template.
def historical_year_path(year):
    return f"TERRACLIMATE_ALL/data/TerraClimate_ppt_{year}.nc"


# fetch is a function supplied by app.py, which can cache retrieved data.
def fetch_historical(fetch, latitude, longitude, start, end, on_fallback_year):
    """Try the aggregate first, then recover from the matching annual files."""
    try:
        # First request the full selected period from the aggregate dataset.
        return fetch(HISTORICAL, latitude, longitude, start, end)
    except TerraClimateError:
        # If that request fails, retrieve each year separately instead.
        annual = []
        for year in range(start, end + 1):
            # Notify the interface of progress before retrieving each annual file.
            on_fallback_year(year)
            annual.append(fetch(historical_year_path(year), latitude, longitude, year, year))
        # Concatenate the annual time series in chronological order.
        return pd.concat(annual)


# Build the path for a warming scenario and baseline year.
# For example, warming=2 selects the plus2C dataset, not a future year.
# The interface currently offers +2 and +3 degrees Celsius.
def scenario_path(warming, year):
    name = f"plus{warming}C"
    return f"TERRACLIMATE_ALL/data_{name}/TerraClimate_{name}_ppt_{year}.nc"


# 4. NETWORK REQUESTS AND ERROR HANDLING
# A custom exception lets app.py recognize data retrieval failures.
class TerraClimateError(ValueError):
    """The remote service failed to return usable point data."""


# path identifies the dataset; params specifies the requested subset.
def request_point(path, params):
    # Allow at most two attempts (one initial request and one retry).
    for attempt in range(2):
        try:
            # The timeout pair is connection seconds and read timeout seconds.
            # The aggregate request uses 15 seconds; other requests use 35.
            response = requests.get(
                f"{NCSS}/{path}", params=params, timeout=(8, 15 if path == HISTORICAL else 35)
            )
            # Convert unsuccessful HTTP responses into exceptions.
            response.raise_for_status()
            return response
        except (requests.ConnectionError, requests.Timeout, requests.HTTPError) as error:
            # A connection failure may not have an HTTP response or status code.
            status = error.response.status_code if error.response is not None else None
            # Retry only transient HTTP 502/503/504 errors or connection/timeouts.
            # On the second failure, propagate the error to the calling function.
            if attempt or (isinstance(error, requests.HTTPError) and status not in {502, 503, 504}):
                raise
            # Wait one second before retrying.
            sleep(1)


# 5. POINT EXTRACTION
# Latitude and longitude are decimal degrees. The server extracts data
# for a grid cell, not an individual rain gauge or an area average.
def fetch_point(path, latitude, longitude, start, end):
    # Exact poles and the dateline are outside the outermost cell centers.
    # Restrict coordinates to the outermost cell centers and request
    # monthly precipitation from January of start through December of end.
    params = {
        "var": "ppt",
        "latitude": min(89.97916, max(-89.97916, latitude)),
        "longitude": min(179.97916, max(-179.97916, longitude)),
        "time_start": f"{start}-01-01T00:00:00Z",
        "time_end": f"{end}-12-01T00:00:00Z",
        "accept": "csv",
    }
    try:
        # Download the CSV text and pass it to the parsing function.
        response = request_point(path, params)
        return parse_point(response.text, start, end)
    # Convert network and parsing failures into a consistent error message.
    except requests.RequestException as error:
        status = error.response.status_code if error.response is not None else None
        detail = f"HTTP {status}" if status else "connection failed or timed out"
    except ValueError as error:
        detail = str(error)
    raise TerraClimateError(f"TerraClimate data for {start}–{end} could not be read ({NCSS}/{path}): {detail}.")


# 6. CSV PARSING AND UNIT CONVERSION
# Convert the server response into a monthly series in millimeters.
def parse_point(csv, start, end):
    # Read comma-separated text into a table without saving a local file.
    frame = pd.read_csv(StringIO(csv))
    # Normalize headers: e.g., ppt[mm] becomes ppt for column lookup.
    headers = {column.lower().split("[")[0].strip(): column for column in frame}
    # Both dates and precipitation are essential for a usable response.
    if not {"time", "ppt"}.issubset(headers):
        raise ValueError("expected time and precipitation columns in the server response")
    # Parse timestamps in UTC, then use calendar months as the index.
    dates = pd.DatetimeIndex(pd.to_datetime(frame[headers["time"]], utc=True))
    months = dates.tz_convert(None).to_period("M")
    # Reject missing or duplicate dates to avoid ambiguous monthly totals.
    if months.hasnans or months.has_duplicates:
        raise ValueError("the server returned missing or duplicate dates")
    # Non-numeric precipitation entries become NaN.
    values = pd.to_numeric(frame[headers["ppt"]], errors="coerce")
    # TerraClimate v1.1 NCSS CSV returns packed ppt values, even with a mm header.
    # Exclude negative and non-finite values, then unpack the stored values.
    # Example: a packed value of 125 represents 12.5 mm with scale 0.1.
    # This is the existing v1.1 service-specific assumption, not a universal
    # precipitation conversion. Recheck it if the upstream encoding changes.
    values = values.where(np.isfinite(values) & (values >= 0)) * 0.1
    # Construct every expected month, including months absent from the CSV.
    expected = pd.period_range(f"{start}-01", f"{end}-12", freq="M", name="Month")
    # Align the returned data to the complete calendar; gaps remain NaN.
    return pd.Series(values.to_numpy(), index=months).reindex(expected)


# 7. ANNUAL PRECIPITATION TOTALS
# Annual precipitation is the sum of January through December (mm/year).
# min_count=12 requires 12 valid monthly values; otherwise the result is
# missing. This prevents an incomplete year from appearing artificially dry.
def annual_totals(monthly):
    yearly = monthly.groupby(monthly.index.year).sum(min_count=12)
    yearly.index.name = "Year"
    return yearly


# 8. PREPARE THE FOUR RESULT TABLES
# Historical charts use historical_years. Comparison charts use the
# scenario index (baseline calendar months), not future calendar dates.
def build_results(historical, scenario, historical_years, warming):
    label = f"+{warming} °C scenario precipitation"
    start, end = historical_years
    # Extract the historical display period and give its column a label.
    past = historical.loc[f"{start}-01":f"{end}-12"].to_frame(PAST)
    # Match historical and scenario precipitation by the same calendar month.
    comparison = pd.DataFrame({PAST: historical.reindex(scenario.index), label: scenario})
    # Return monthly and annual historical tables, then monthly and annual comparisons.
    return past, annual_totals(past), comparison, annual_totals(comparison)


# 9. CREATE THE FOUR CHARTS
# This generator yields one Matplotlib figure at a time.
# The order matches the four tables returned by build_results.
def make_charts(frames, latitude, longitude, warming):
    titles = (
        "Monthly historical precipitation",
        "Annual historical precipitation",
        f"Monthly historical vs. +{warming} °C scenario precipitation",
        f"Annual historical vs. +{warming} °C scenario precipitation",
    )
    for index, (frame, title) in enumerate(zip(frames, titles)):
        # Even-numbered positions (0 and 2) are monthly; 1 and 3 are annual.
        monthly = index % 2 == 0
        # Figure dimensions are in inches; constrained layout fits labels.
        figure = Figure(figsize=(11, 4), layout="constrained")
        axes = figure.subplots()
        # Monthly x coordinates are dates; annual coordinates are integer years.
        x = frame.index.to_timestamp() if monthly else frame.index.to_numpy()
        # Numerical positions preserve the spacing of the time series for regression.
        positions = np.arange(len(frame))
        # Bar widths are measured in days for monthly plots and years for annual plots.
        width = 12 if monthly else 0.36
        # Assign consistent colors and shifts to historical and scenario columns.
        for column, color, shift in zip(frame, ("#15798b", "#b7522a"), (-0.5, 0.5)):
            # Historical-only bars are centered; comparison bars sit side by side.
            offset = 0 if index < 2 else width * shift
            shifted = x + pd.to_timedelta(offset, unit="D") if monthly else x + offset
            axes.bar(shifted, frame[column], width=width, label=column, color=color)
        # Fit a descriptive linear trend only to the two historical charts.
        if index < 2:
            values = frame[PAST].to_numpy(dtype=float)
            # Exclude missing and non-finite observations from the regression.
            valid = np.isfinite(values)
            # At least two valid observations are needed to fit a straight line.
            if valid.sum() >= 2:
                # Ordinary least squares estimates slope and intercept for y = a + b*x.
                # The slope is change per month or year, depending on the chart.
                # This line is descriptive; the app does not report significance tests.
                fit = linregress(positions[valid], values[valid])
                axes.plot(x, fit.intercept + fit.slope * positions,
                          color="#9d3427", linewidth=1.5, label="Linear trend")
        # Display the selected coordinates and units so charts remain interpretable.
        axes.set_title(f"{title}\nSelected point ({latitude:.4f}, {longitude:.4f})")
        axes.set_xlabel("Month" if monthly else "Year")
        axes.set_ylabel("Precipitation (mm/month)" if monthly else "Precipitation (mm/year)")
        # Annual axis labels should be whole calendar years.
        if not monthly:
            axes.xaxis.set_major_locator(MaxNLocator(integer=True))
        axes.legend(loc="upper left")
        axes.grid(axis="y", alpha=0.2)
        # yield returns this figure and resumes the loop for the next chart.
        yield figure


# 10. EXPORT THE RESULTS
# Create four CSV tables and one multipage PDF inside a ZIP archive.
# CSV files can be opened in spreadsheets or statistical software.
def export_zip(frames, figures, historical_years, scenario_years, warming):
    first, last = historical_years
    start, end = scenario_years
    # Include selected date ranges and warming level in the output filenames.
    filenames = (
        f"Historical_Monthly_Prep_{first}_{last}.csv",
        f"Historical_Yearly_Prep_{first}_{last}.csv",
        f"ClimateChange_Monthly_Prep_plus{warming}C_{start}_{end}.csv",
        f"ClimateChange_Yearly_Prep_plus{warming}C_{start}_{end}.csv",
    )
    # Store the PDF and ZIP in memory rather than creating temporary disk files.
    pdf_buffer, zip_buffer = BytesIO(), BytesIO()
    # Write each figure to its own page in the PDF.
    with PdfPages(pdf_buffer) as pdf:
        for figure in figures:
            pdf.savefig(figure)
    # A with block closes and finalizes the archive automatically.
    with ZipFile(zip_buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, frame in zip(filenames, frames):
            # Add units to column headings based on the monthly or annual index.
            unit = "mm/month" if frame.index.name == "Month" else "mm/year"
            csv = frame.rename(columns=lambda column: f"{column} ({unit})").to_csv()
            # Write the CSV text directly into the ZIP archive.
            archive.writestr(name, csv)
        # Add the completed PDF to the same archive.
        archive.writestr("Time-series_Plots.pdf", pdf_buffer.getvalue())
    # Return the binary ZIP contents to app.py for the download button.
    return zip_buffer.getvalue()
