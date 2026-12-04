# Infographic footer: sources

The strip appended below every infographic (Step 08, and Step 09 corrections). Its layout follows the T01 footer of transcript-to-visual (`GTM/transcript-to-visual/references/assets/t01-footer.png`): 1398 × 117, rendered at 2× (2796 × 234).

| File | Source |
|---|---|
| `tech-samrajya-logo.png` | The Tech Samrajya company logo from its LinkedIn page (linkedin.com/company/tech-samrajya, `og:image`, 200 × 200), fetched 2026-12-04. It replaced the personal portrait when the brand changed from the person to the company. |
| `parth-patil-portrait.png` (no longer used) | Cropped from a screenshot of Parth Patil's LinkedIn profile (linkedin.com/in/parthpatilofficial) that the user provided on 2026-12-01. The source is about 146 px across, so for sharper print sizes replace it with the original photo. |
| `techsamrajya-mark.svg` | https://www.techsamrajya.com/_next/static/media/Logo.9c8e7502.svg (site logo mark), fetched 2026-12-01 |
| `techsamrajya-wordmark.svg` | https://www.techsamrajya.com/_next/static/media/LogoName.1454a116.svg ("TECH SAMRAJYA" wordmark), fetched 2026-12-01 |
| `footer.html` | Layout source for both tones (`TONE` = `light` or `dark`) |
| `footer-light.png`, `footer-dark.png` | Built from `footer.html` |

## Rebuild after changing the name, photo or logo

Run from this folder:

```sh
CH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
for t in light dark; do
  sed "s/TONE/$t/" footer.html > .build-$t.html
  "$CH" --headless=new --disable-gpu --hide-scrollbars --force-device-scale-factor=2 \
    --default-background-color=00000000 --window-size=1398,117 \
    --screenshot="$PWD/footer-$t.png" "file://$PWD/.build-$t.html"
  rm .build-$t.html
done
```

Open both PNGs to check them before the next run. Footers already in earlier runs are not changed.
