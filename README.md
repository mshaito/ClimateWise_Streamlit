# ClimateWise v1.0

An interactive Streamlit application for exploring historical precipitation and warming scenarios at a selected land location. Streamlit adaptation by Mohammad Shaito, PhD. Original Colab notebook by Qianjin Zheng and Adnan Rajib, Hydrology and Hydroinformatics Innovation (H2I) Lab, University of Texas at Arlington.

**Live application:** https://climatewiseapp.streamlit.app/

## 1. Project files

| File | Purpose |
| --- | --- |
| app.py | Interface, location selection, settings, caching, results and downloads |
| climate.py | Data retrieval, cleaning, aggregation, trend lines, plots and exports |
| requirements.txt | Python libraries and compatible version ranges |
| README.md | Installation, operation and scientific interpretation |

## 2. Installation for beginners

Install Python 3.11 or newer from https://www.python.org/downloads/. Extract the project files into one folder. Open Terminal (macOS/Linux) or PowerShell (Windows), and navigate to that folder using `cd` followed by its path. Run:

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On systems where Python is named `python3`, substitute that command. Open the local URL printed in the terminal. Press Ctrl+C in the terminal to stop the application. For an isolated installation, first create a virtual environment with `python -m venv .venv`, then activate it with `source .venv/bin/activate` on macOS/Linux or `.venv\Scripts\Activate.ps1` in PowerShell.

For online deployment, upload the files to GitHub and select `app.py` as the entry point in [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud).

## 3. Running an analysis

1. Choose a land location by searching for a city or country in English, clicking the map, entering decimal-degree coordinates, or using the browser location button. A country search provides a starting point, not a national average. Browser location requires permission.
2. Check the blue pin and coordinates. Latitude ranges from -90 to 90 and longitude from -180 to 180; negative values indicate south and west. The map has a more limited latitude range than the coordinate fields.
3. In Analysis settings, choose historical years, a +2 °C or +3 °C scenario, and scenario comparison years. The interface offers years 1950 through 2025, subject to data availability.
4. Click **Run analysis**. Allow time for remote retrieval, especially for long scenario ranges. On mobile, open the sidebar to access settings.
5. Review historical trends and scenario comparison tabs. Download the ZIP to retain the tables and figures. Rerun after changing settings; the last successful results may remain visible until then.

## 4. Scientific methodology

ClimateWise requests the `ppt` precipitation variable from the TerraClimate THREDDS NetCDF Subset Service for a single geographic grid cell, not a station observation or regional average. It first requests the historical aggregate; if that fails, it retrieves individual annual files. Scenario files are retrieved one year at a time. The application caches successful point retrievals for up to 24 hours.

The parser converts timestamps to calendar months, rejects duplicate or missing dates, and aligns the observations to a complete monthly calendar. Non-numeric, negative and non-finite precipitation values are treated as missing. The existing implementation multiplies packed precipitation values by 0.1 to obtain millimeters (e.g., 125 becomes 12.5 mm). This is a service-specific encoding assumption and should be checked against the source metadata if the service changes.

Annual precipitation is the sum of all 12 monthly values in mm/year. If any month is missing, the annual total is missing, not zero. Monthly precipitation is expressed in mm/month. Historical and scenario values are aligned by baseline calendar month before comparison.

TerraClimate applies warming adjustments to its historical baseline. Scenario comparison years are baseline years, not predicted future calendar years. The supplied original README records that the original notebook used a +2 °C file while its output labels referred to +4 °C; the current application uses +2 °C and +3 °C labels and corresponding paths.

Historical plots include a descriptive ordinary least squares trend line when at least two finite observations are available. The line is y = a + bx, where x is the time-step index, a is the intercept and b is the slope. The slope describes change per month or year, depending on the chart. The application does not report significance tests or adjust for seasonality or autocorrelation. Do not interpret the line as a causal or statistically significant trend without further analysis.

## 5. Results and downloads

| Output | Interpretation |
| --- | --- |
| Historical monthly | Monthly precipitation and descriptive trend |
| Historical annual | Annual totals and descriptive trend |
| Scenario monthly | Historical and warming-adjusted values for matching baseline months |
| Scenario annual | Historical and warming-adjusted annual totals for matching baseline years |

The comparison tables display count (available observations), mean, standard deviation (sample SD), minimum and maximum. Missing values are excluded from these summaries. The ZIP contains four CSV files and a four-page `Time-series_Plots.pdf`. CSV column headings include units; missing values remain blank. Filenames identify the chosen periods and warming level.

## 6. Troubleshooting

- **No precipitation data:** Select another land point; ocean cells may have no data.
- **Remote service failure:** Check internet access and retry. Technical details are available in the application error panel for TerraClimate retrieval failures.
- **Slow analysis:** Reduce the scenario comparison range; each year requires a separate request when not cached.
- **Location permission denied:** Use search, map selection or manual coordinates instead.
- **Missing months:** Do not replace missing values with zero. Incomplete annual totals are intentionally unavailable.
- **Installation failure:** Check the Python version and install the dependencies in the same environment used to launch Streamlit.

## 7. Reproducibility and limitations

Record the selected coordinates, both year ranges, warming level, retrieval date, application source revision and dependency versions. Keep the downloaded ZIP with the research record. The dependency ranges are not an exact lockfile; `python -m pip freeze` can record the installed versions. Remote datasets may be updated, so later retrievals need not be identical. The application uses one grid cell and does not perform spatial averaging, uncertainty quantification or formal trend significance testing.

## 8. Sources and learning resources

- [TerraClimate, Climatology Lab](https://www.climatologylab.org/terraclimate.html)
- [Unidata THREDDS NetCDF Subset Service](https://docs.unidata.ucar.edu/tds/5.10/userguide/ncss_grid.html)
- [Abatzoglou et al. (2018)](https://doi.org/10.1038/sdata.2017.191)
- [Qin et al. (2020)](https://doi.org/10.1038/s41558-020-0746-8)
- [Original workshop material](https://serc.carleton.edu/hydromodules/steps/246266.html)
- [Python tutorial](https://docs.python.org/3/tutorial/)
- [Streamlit](https://docs.streamlit.io/), [Folium](https://python-visualization.github.io/folium/latest/), [GeoNames](https://www.geonames.org/)
- [pandas](https://pandas.pydata.org/docs/), [NumPy](https://numpy.org/doc/), [SciPy linear regression](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.linregress.html), [Matplotlib](https://matplotlib.org/stable/), [Requests](https://requests.readthedocs.io/)
