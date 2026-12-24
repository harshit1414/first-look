# First Look

**[▶ Download the demo video](docs/first-look-demo.mp4?raw=true)** (78 seconds, 14 MB, sample data)

Give it a startup's pitch deck (PDF). It researches the claims on the web and shows a one-page result that answers two separate questions: is it a good company, and does it fit your fund? Behind it is a full research memo and 10 questions for the founders.

It is a first look to help you prepare for a call. **It is not due diligence.**

![Sample result page, showing a made-up company](docs/sample-result.png)

*Sample data: the company, the fund and every source in this picture are invented.*

## What you need

- A Mac.
- Python 3.10 or newer, from [python.org/downloads](https://www.python.org/downloads/).
- Your own Anthropic API key, with some credit on it. Create it at [platform.claude.com](https://platform.claude.com) and set a monthly spend limit first.
- About $3 of credit for each deck. A run stops at about $5.

## Steps

1. Install Python from the link above.
2. At the top of this page, click the green **Code** button, then **Download ZIP**.
3. Open the ZIP in your Downloads folder, and move the folder it makes somewhere permanent, such as Documents.
4. Open the folder and double-click **Start First Look.command**.
5. macOS will probably block it because it came from the internet (it says the developer can't be identified, or that it can't check the file). If you trust where you got this: open **System Settings > Privacy & Security**, scroll down, click **Open Anyway**, then double-click the file again.
6. A small Terminal window opens and sets things up. The first start takes a few minutes. Keep that window open while you use it.
7. A page opens in your browser. Paste your API key and press **Save**.
8. Give it your fund's website, or a few lines about how you invest. Check the profile it fills in, and correct it.
9. Drag in a deck (PDF, up to 24 MB). It takes about ten to fifteen minutes. Keep your Mac awake.
10. Read the result, then open the full research to check the sources.

## What leaves your Mac

- **To Anthropic**, using your key: the whole deck, your fund profile, and anything you add about your fund.
- **Web searches** made during the research include the company's name, people and topics from the deck. The app is told not to search for the deck's private figures, but check that you are allowed to research a deck before you drop it in.
- **To websites:** it opens the pages it cites to check the quotes, and reads your fund's website if you give one.
- **Also:** setup downloads Python packages, and the pages load fonts from Google.

Your key, profile, decks and results are saved only in the folder you downloaded. There is no server of ours.

## Known limits

- It can miss competitors, and it can fail to confirm things that are true.
- It can label a claim as wrong when it isn't, or miss one that is. Open the source before you repeat it to anyone.
- Most revenue, margin and pipeline claims can only be shown by the company.
- A quote is put in quotation marks only when the words were found on the page.
- A result with a yellow warning at the top needs checking before you rely on it.
- Tested on a handful of decks, mostly early-stage climate companies.

## If something goes wrong

See [READ ME FIRST.txt](READ%20ME%20FIRST.txt).

No licence has been chosen yet, so all rights are reserved.
