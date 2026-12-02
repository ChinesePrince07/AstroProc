# Security policy

## Reporting a problem

Please report a security problem privately, not in a public issue. On the repository page open the
**Security** tab, choose **Report a vulnerability**, and describe what you found. Only you and the
maintainer see it. Include the tool and its version, your system, and the smallest steps or file
that show the problem.

This is a personal project maintained in spare time. Reports are read and answered as soon as
possible, with no guaranteed response time. If a report is confirmed, the fix is released as soon
as it is ready and you are credited in the changelog if you wish.

## What counts

AstroProc runs on your own computer, on your own files. Things worth reporting:

- a crafted image, video, FITS, SER or settings file that makes a tool run code, write outside its
  results folder, or overwrite or delete your files (the tools are meant to only read originals);
- anything in the downloads (Gaia through VizieR, JPL, catalogue and map downloads) that skips
  certificate checks, follows a redirect to another host, or writes outside the cache;
- the setup scripts or the build scripts doing something other than what they say (setup fetches
  [uv](https://docs.astral.sh/uv) and Python; read `_tools/setup_all.py` and the scripts if you prefer to
  install uv yourself);
- a leak of private information: your observing site, paths or identity written into results,
  logs or shared files where the documentation says they are not.

Not security problems, so ordinary issues: wrong or ugly results, crashes on a bad frame, slow
runs.

## Supported versions

Only the latest release and the current `main` get fixes. The tools are versioned separately; use
the newest version of each.

## Good practice for users

- Keep your photo originals backed up. The tools only read them, but backups are for surprises.
- Do not run settings files or tool folders from sources you do not trust: settings are code-free
  JSON, but a tool folder is Python.
- Before you share a log, `report.json` or `gear.json`, look for your site, GPS tags and folder
  paths.
