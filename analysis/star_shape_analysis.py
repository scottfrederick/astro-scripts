#!/usr/bin/env python3
"""
star_shape_analysis.py - Measure star clarity (FWHM) and tracking-error
streaking (elongation + streak-direction alignment) in a set of FITS subs.

For each frame it detects stars, measures each star's intensity-weighted
second moments to get semi-major/minor axes, then reports:
  - med_fwhm        : median star FWHM in pixels (focus / seeing / clarity;
                      lower = sharper)
  - med_elong       : median elongation a/b of stars (1.0 = perfectly round)
  - p90_elong       : 90th-percentile elongation (worst stars)
  - frac_streak     : fraction of stars with elongation > 1.3 (streaked)
  - pa_concentration: 0..1, how aligned the elongated stars' long axes are.
                      High (>~0.5) + high frac_streak => tracking/guiding
                      error (all stars streak the SAME direction). Low =>
                      random (likely optical/seeing, not tracking).
  - mean_streak_pa  : mean position angle (deg) of the streaking

Usage:
  star_shape_analysis.py FILE.fit [FILE2.fit ...]          # per-frame lines
  star_shape_analysis.py --csv OUT.csv DIR_OR_FILES...     # batch to CSV
  star_shape_analysis.py --json FILE.fit                   # machine-readable

Needs: numpy, scipy, astropy. On NixOS set LD_LIBRARY_PATH to a gcc-lib
containing libstdc++.so.6 before running (see run_analysis.sh wrapper).
"""
import sys, os, glob, csv, json
import numpy as np
from astropy.io import fits
from scipy import ndimage


def analyze(path, thresh_sigma=8.0, min_pix=5, max_pix=400, edge=20,
            max_elong_valid=6.0, streak_thresh=1.3):
    data = fits.getdata(path).astype(np.float64)
    if data.ndim > 2:
        data = data[0]
    h, w = data.shape

    med = float(np.median(data))
    mad = float(np.median(np.abs(data - med))) + 1e-6
    sigma = 1.4826 * mad
    thr = med + thresh_sigma * sigma

    mask = data > thr
    lbl, n = ndimage.label(mask)
    if n == 0:
        return dict(path=path, nstars=0, insufficient=True)

    labels = np.arange(1, n + 1)
    sizes = ndimage.sum(np.ones_like(lbl), lbl, labels)
    sub = data - med  # background-subtracted weights

    keep = (sizes >= min_pix) & (sizes <= max_pix)
    cand = labels[keep]
    if len(cand) == 0:
        return dict(path=path, nstars=0, insufficient=True)

    # bounding boxes let us work on small cutouts, not the whole frame
    slices = ndimage.find_objects(lbl)

    elong, fwhm, pa = [], [], []
    for lab in cand:
        sl = slices[lab - 1]
        if sl is None:
            continue
        ys, xs = sl
        if (xs.start < edge or xs.stop > w - edge or
                ys.start < edge or ys.stop > h - edge):
            continue
        cut = sub[sl]
        m = lbl[sl] == lab
        wgt = np.where(m, cut, 0.0)
        wsum = wgt.sum()
        if wsum <= 0:
            continue
        yy, xx = np.mgrid[0:cut.shape[0], 0:cut.shape[1]]
        cx = (xx * wgt).sum() / wsum
        cy = (yy * wgt).sum() / wsum
        mxx = (wgt * (xx - cx) ** 2).sum() / wsum
        myy = (wgt * (yy - cy) ** 2).sum() / wsum
        mxy = (wgt * (xx - cx) * (yy - cy)).sum() / wsum
        common = np.sqrt(max(((mxx - myy) / 2) ** 2 + mxy ** 2, 0.0))
        a2 = (mxx + myy) / 2 + common
        b2 = (mxx + myy) / 2 - common
        if b2 <= 0.05:
            continue
        e = np.sqrt(a2) / np.sqrt(b2)
        if e > max_elong_valid:   # hot column / cosmic / artifact
            continue
        elong.append(e)
        fwhm.append(2.3548 * np.sqrt((a2 + b2) / 2))
        pa.append(np.degrees(0.5 * np.arctan2(2 * mxy, mxx - myy)) % 180)

    if len(elong) < 5:
        return dict(path=path, nstars=len(elong), insufficient=True)

    elong = np.array(elong); fwhm = np.array(fwhm); pa = np.array(pa)
    el_mask = elong > streak_thresh
    pa_el = pa[el_mask]
    if len(pa_el) >= 3:
        ang = np.radians(2 * pa_el)  # PA mod 180 -> double-angle for circ stats
        R = np.sqrt(np.mean(np.cos(ang)) ** 2 + np.mean(np.sin(ang)) ** 2)
        mean_pa = (np.degrees(0.5 * np.arctan2(
            np.mean(np.sin(ang)), np.mean(np.cos(ang)))) % 180)
    else:
        R = float('nan'); mean_pa = float('nan')

    return dict(
        path=path,
        nstars=int(len(elong)),
        med_fwhm=round(float(np.median(fwhm)), 3),
        med_elong=round(float(np.median(elong)), 4),
        p90_elong=round(float(np.percentile(elong, 90)), 4),
        frac_streak=round(float(np.mean(el_mask)), 4),
        pa_concentration=round(float(R), 4),
        mean_streak_pa=round(float(mean_pa), 2),
    )


def expand(args):
    files = []
    for a in args:
        if os.path.isdir(a):
            files += sorted(glob.glob(os.path.join(a, "*.fit")))
            files += sorted(glob.glob(os.path.join(a, "*.fits")))
        else:
            files.append(a)
    return files


def main():
    argv = sys.argv[1:]
    out_csv = None
    out_json = False
    if argv and argv[0] == "--csv":
        out_csv = argv[1]; argv = argv[2:]
    elif argv and argv[0] == "--json":
        out_json = True; argv = argv[1:]

    files = expand(argv)
    if not files:
        print("usage: star_shape_analysis.py [--csv OUT.csv|--json] FILES_OR_DIRS")
        sys.exit(1)

    results = []
    for i, f in enumerate(files, 1):
        try:
            r = analyze(f)
        except Exception as e:
            r = dict(path=f, error=str(e))
        results.append(r)
        if not out_csv and not out_json:
            name = os.path.basename(f)
            if r.get("insufficient") or r.get("error"):
                print(f"{i:3d}/{len(files)} {name}  -> {r.get('error','few stars')}")
            else:
                print(f"{i:3d}/{len(files)} {name}")
                print(f"      FWHM={r['med_fwhm']}px  elong med={r['med_elong']} "
                      f"p90={r['p90_elong']}  streak_frac={r['frac_streak']}  "
                      f"PA_conc={r['pa_concentration']} PA={r['mean_streak_pa']} "
                      f"(n={r['nstars']})")
        else:
            sys.stderr.write(f"\r{i}/{len(files)}   ")
            sys.stderr.flush()

    if out_csv:
        keys = ["path", "nstars", "med_fwhm", "med_elong", "p90_elong",
                "frac_streak", "pa_concentration", "mean_streak_pa"]
        with open(out_csv, "w", newline="") as fh:
            wri = csv.DictWriter(fh, fieldnames=keys, extrasaction="ignore")
            wri.writeheader()
            for r in results:
                wri.writerow(r)
        sys.stderr.write(f"\nwrote {out_csv}\n")
    elif out_json:
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
