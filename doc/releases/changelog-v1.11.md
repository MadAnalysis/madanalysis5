# Release v1.11

## New features since last release

* Restframes framework has been impelemented for expert mode
* MA5 reads native HepMC3 ASCII files alongside HepMC2 files.
  Thanks to Sihyun Jeon for the initial implementation in [PR #324](https://github.com/MadAnalysis/madanalysis5/pull/324).

## Improvements

* Statistical inference has been moved to Spey
* The validation module has been rebranded (for now)
* Moving the file incuding the link to all PAD analyses to github (see [PR321](https://github.com/MadAnalysis/madanalysis5/pull/321))

## Bug fixes
* Bug fix in the HistFrequency module of SampleAnalyzer
  (The first time an entry was found, it was not added to the histo)
* Fixing the PAD installation due to change in the metadata management of the dataverse (see [PR319](https://github.com/MadAnalysis/madanalysis5/pull/319))
* Region removal was missing from the CLI (see [PR321](https://github.com/MadAnalysis/madanalysis5/pull/321))
* Problem when histogram binning is changed abd job resubmission: see [PR322](https://github.com/MadAnalysis/madanalysis5/pull/322)
* Bug fix with histogram statistics (su of the squared weights): see [PR322](https://github.com/MadAnalysis/madanalysis5/pull/322)
* Fixed a bug affecting the dataset information displayed in the reports after job resubmission, in particular when changing the `weighted_events` setting.
* Fixed a bug affecting the treatment of histogram bins and overflows in the reports when using the `logX` option.
* Fixed a spurious warning issued by the `plot` command when attaching a histogram to a subset of equivalent regions.
* Fixed a bug affecting the calculation of event yields and cut efficiencies in the reports for samples containing negative event weights.
* Corrected the calculation of the corresponding statistical uncertainties, taking into account the sums of squared event weights and the correlations between the numbers of events before and after each cut.
* Fixed a bug preventing the generation of reports when the figure of merit is undefined, in particular for samples containing negative event weights. Undefined results are now displayed as `N/A`.
* Corrected the calculation of the statistical uncertainties associated with several figures of merit.
* Fixed a bug affecting the ordering and labelling of object definitions and event selections in the cutflow summary tables of the reports.

## Contributors

This release contains contributions from (in alphabetical order):

* Jack Y. Araz
* Benjamin Fuks
* Sihyun Jeon
