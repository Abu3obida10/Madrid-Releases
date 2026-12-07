# Channel logos

One file per channel in `channels_frequencies.json` that carries a satellite line and has a logo we could ground.
`provenance.json` is the record the sources screen reads: for every file here it names the channel, the surface the
logo came from, the page and image URL, what the source calls the channel, and the evidence that ties them together.
`provenance.md` is the same record for reading.

## How the app finds these

`provenance.json` carries `base_url`, the raw GitHub URL of this directory on the branch the app trusts, and each
channel carries `logo_file` relative to it. One URL per channel, no worker involvement: a new logo here never needs
the worker's own file list to learn about a new directory. The provenance file itself is read from the same place
(`/logos/provenance.json` on that branch). A channel with no `logo_file` has no logo and gets no image - never a broken
one. Checked 2026-12-07: the png returns `200 image/png` and this file returns `200`.

## What the statuses mean

- `verified_official` - the logo came from the channel's or the broadcaster's own surface (official site, press or
  brand kit, official app listing, official social avatar) and that surface names the channel.
- `verified_licensed_distributor` - the rights holder or an officially licensed distributor publishes the logo for
  this channel.
- `unverified` - no grounded source was found. These channels carry no file here; nothing was invented to fill the gap.
- `verified_company_wordmark` - on `extra_assets` only: the parent company's wordmark, not a channel logo. It is not
  attributed to any channel.

Aggregators, fan sites and reseller playlists were never used as a source. A channel with no file is a channel whose
logo is still unknown, not a channel that has no logo.

## Numbers

54 channels in scope (of 70 in the frequencies file; 16 carry no satellite line). 31 `verified_official`,
9 `verified_licensed_distributor`, 14 `unverified` with no file. 41 PNG + 1 SVG on disk, plus the Thmanyah wordmark.

`beinsports1turkey.png` and `beinsports2turkey.png` are 83x64, the smallest files here; they are the broadcaster's own
published marks at the size its site serves, not thumbnails of a larger asset.

## Two things the app needs to know

`renders_on` marks the one file that is a white mark on a transparent field: `mbcaction` reads on a dark surface and
its letters disappear on a light one, so draw it on a dark card or behind a dark plate. The other 40 bring their own
background: `arryadia` and `sharjahsport` are white-heavy but carry an opaque white field, so they read anywhere.

`mbcaction.svg` is the vector source for that channel's png. The png is a faithful render of it - white letters, yellow
M - and the svg is there for anyone who wants to draw it at another size.
