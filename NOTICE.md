# Notice

Karma calculation server, copyright 2026 Aditya Sharma. Licensed under the GNU Affero General Public License, version 3 only.

It uses this work by other people.

| Work | Licence | How it is used |
|---|---|---|
| [PyJHora 4.7.0](https://pypi.org/project/PyJHora/) by Sundar Sundaresan | AGPL 3.0 | Installed with pip. Some results are corrected in memory. Its files are not changed. |
| [Swiss Ephemeris](https://www.astro.com/swisseph/) by Astrodienst AG, through [pyswisseph](https://pypi.org/project/pyswisseph/) | AGPL 3.0 | Planet positions. The three `.se1` files in `server/ephe` are Swiss Ephemeris data files, unchanged. |
| [GeoNames](https://www.geonames.org/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Town names, coordinates and population in `server/kj_india_places.db` and `server/kj_world_places.db`, selected and reformatted. |

The other packages in `server/requirements.txt` are installed with pip under their own licences.
