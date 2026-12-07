# Put your post images here

Instagram's API only accepts **JPEG** (`.jpg` / `.jpeg`), 320–1440 pixels wide,
aspect ratio between 4:5 and 1.91:1.

Drop files in this folder, commit them, then reference them by path:

```
jarvis post media/my-photo.jpg | Your caption here
```

That works because the repo is served by GitHub Pages (see `SETUP.md`, step 4), so
`media/my-photo.jpg` turns into a public URL Instagram can download.

Do not put anything private in here — Pages makes every file in this repository public.
