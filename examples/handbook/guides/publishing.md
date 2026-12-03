# Publish and share the handbook

A generated handbook is a directory of ordinary HTML, CSS, JavaScript, and copied assets. Copy that directory to a USB drive, internal file share, or static web host.

## Keep your artwork local

Images placed under the source folder are copied into the generated site, so a page can include them with a relative path:

![A simple route map with an offline marker](../assets/offline-map.svg)

The copy of this handbook includes that map. Relative image and page links keep working when the site is moved into a subdirectory or opened locally in a browser.

## Share one archive

Doc Forge also adds a ZIP download to the site. The archive contains the whole handbook so readers can save it and browse offline.

## Check links before sharing

The build reports missing local page and asset targets with their source file and link text. Fix those references in the Markdown before distributing the handbook. External links are left alone.
