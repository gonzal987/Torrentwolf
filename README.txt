TORRENTWOLF - FAQ / HELP
========================

This file answers the most common questions about the project and its GitHub page.
It is written in English because it is the most universal language. You can paste it into
a translator (for example translate.google.com or deepl.com) to read it in your own language.
The program itself can be switched to other languages in Settings -> Appearance and language.


1. WHAT IS TORRENTWOLF?
-----------------------
A desktop program (Windows first) that downloads torrents (magnet links and .torrent files),
direct links and eD2K/Kad (eMule) links, with a built-in antivirus that scans every file when it
finishes downloading and asks you what to do if it finds a threat:
  - Put in quarantine
  - Allow the download
  - Delete the malicious file and stop the download
It also has a movie index (information only, no downloads) and a search bar for the eD2K/Kad networks.


2. HOW DO I DOWNLOAD IT FROM GITHUB?
------------------------------------
  a) On the repository page click the green "Code" button -> "Download ZIP".
  b) Extract the ZIP to a normal folder (for example C:\Torrentwolf). Do not run it from inside the ZIP.
  c) Or, if you use Git:   git clone <the repository URL>
For stable versions, look at the "Releases" section on the right side of the repository page.


3. HOW DO I RUN IT?
-------------------
Windows:
  1. Install Python 3.10, 3.11, 3.12 or 3.13 from https://www.python.org/downloads/
     (tick "Add Python to PATH" in the installer).
     IMPORTANT: Python 3.14 or newer does NOT work yet (the libtorrent library has no build for it).
     You can have several Python versions installed; the launcher picks a compatible one.
  2. Double-click "iniciar.bat". The first time it installs the required packages (needs Internet).
  3. If something fails, open "instalacion.log" - it contains the error message.
Linux / macOS (torrent and link features):
     pip install -r requirements.txt
     python3 main.py


4. THE PROGRAM SAYS "PYTHON NOT FOUND" OR PIP FAILS
---------------------------------------------------
  - "Python not found": install Python (step 3) and make sure "Add Python to PATH" was ticked.
  - "Could not find a version that satisfies libtorrent": you have Python 3.14+. Install Python 3.13
    next to it; iniciar.bat will use it automatically.


5. WINDOWS SMARTSCREEN / MY ANTIVIRUS COMPLAINS
-----------------------------------------------
  - The project is open source Python code; there is no compiled .exe made by the author, so
    SmartScreen warnings usually come from running a downloaded .bat file. Read iniciar.bat (it is a
    short text file) and choose "Run anyway" only if you are comfortable with it.
  - The first time you use eMule, the program downloads the official portable aMule from its project
    page. Some antivirus programs may inspect it; it is a normal file-sharing program.
  - The test file created by "Antivirus -> Test the alert" is the harmless industry-standard EICAR test string.
    Your own antivirus WILL flag it - that is the point of the test.


6. WHERE ARE MY SETTINGS AND DOWNLOADS?
---------------------------------------
  - Settings, quarantine, signatures and eMule configuration: the "datos" folder next to main.py.
    It may contain your settings and the local aMule password - never upload it anywhere.
  - Downloads: the folder you choose in Settings -> Download folder (default: "Descargas" next to the program).
    eMule files go to <download folder>\eMule\Incoming.


7. EMULE (eD2K / KAD) DOES NOT CONNECT OR HAS LOW ID
----------------------------------------------------
  - Wait 1-3 minutes: Kad needs time to find nodes and eD2K needs to reach a server.
  - Make sure your firewall allows Torrentwolf/aMule. Windows may ask for permission the first time.
  - For "High ID" (faster downloads) open TCP 4662 and UDP 4672 on your router and forward them to your PC.
  - eMule only downloads while Torrentwolf is open.
  - Settings -> eMule lets you change ports and limits, then "Apply and restart eMule".


8. THE MOVIES SECTION IS EMPTY OR SLOW
--------------------------------------
  - It needs Internet: it reads public data (Wikidata, Wikipedia, IMDb public datasets).
  - The first load can take several seconds; the lists are then saved on your PC and open instantly.
  - It is an index only. It has no download buttons and no links to copyrighted content.
  - Optional: a free TMDb key (Settings -> Movies, or a file called clave_tmdb.txt next to main.py)
    gives better covers and new releases.


9. IS IT LEGAL?
---------------
The program is a neutral download client, like any other torrent or eMule client. It only downloads what YOU
tell it to. Downloading or sharing copyrighted material without permission is illegal in many countries and
that responsibility is yours. Use it for legal content (Linux distributions, open-source software,
public-domain and Creative Commons media, your own files...).
The authors do not provide, index or link to infringing content.


10. HOW DO I CHANGE THE LANGUAGE? CAN I ADD MINE?
-------------------------------------------------
  - Change it in Settings -> Appearance and language (it applies immediately).
  - To add a language, read TRANSLATING.md: it only needs a JSON file in the "idiomas" folder.
    You can translate the English file (idiomas/en.json) with any tool and send it to the project as a Pull Request.


11. HOW DO I REPORT A BUG OR SUGGEST A FEATURE?
-----------------------------------------------
Open an "Issue" on the GitHub page and include:
  - Your Windows version and the Python version (run: python --version).
  - What you did, what you expected and what happened (screenshots help).
  - The contents of "instalacion.log" if it is an installation problem.
Never post passwords, your "datos" folder or private links.


12. HOW CAN I CONTRIBUTE?
-------------------------
Fork the repository, make your change, run the tests (see README.md, section "Tests") and open a Pull Request.
Translations, bug fixes and documentation improvements are all welcome.


13. HOW DO I UNINSTALL IT?
--------------------------
Close Torrentwolf and delete its folder. Nothing is written to the registry or to other places. If you want to keep
your settings, copy the "datos" folder first. Downloaded files stay in your download folder.
