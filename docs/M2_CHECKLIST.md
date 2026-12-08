# M2 manual checklist

Short list of what only a person can check. Labels are the Swedish texts from `frontend/src/i18n/sv.json` (the English ones are in `en.json`). Git Bash, from `D:/costbook`. Steps marked *(optional)* can be skipped.

## Start

1. **Git Bash:** `./scripts/check-all.sh`. It should end with "All checks passed." and report 0 skipped tests. If not, read the first red line.
2. **Git Bash, window 1:** `./scripts/start-api.sh`. It should end with the API running on port 8000. If the database is not running, see README.md ("If the database is not running").
3. **Git Bash, window 2:** `./scripts/start-frontend.sh`. Open **http://localhost:5173** in the browser and sign in.

## Ingredients

4. Open **Ingredienser**. With no ingredients you should see "Inga ingredienser än. Lägg till din första, så räknar vi ut vad den kostar per liter, kilo eller styck."
5. Click **Ny ingrediens**. Name "Vodka", kind **Vätska**, tick **Lägg till pris nu**. Price "312", **Antal förpackningar** "1", **Storlek på en förpackning** "70", **Enhet** "cl". Click **Spara**. You should see "Sparat: Vodka · ..." and Vodka in the list with a price "kr per l".
6. Click **Vodka**. You should see **Pris just nu**, the heading **Prishistorik (utan moms)**, and one row tagged **Gäller nu**.

## Prices

7. Under **Lägg till pris**, add a price dated today. Then add one with an older **Datum**. After the older one you should read "Sparat. Priset som gäller nu är fortfarande ..., för det nyare datumet vinner." The tag **Gäller nu** stays on the newest date, and the history is newest first.
8. Press Tab to a **Ta bort** button and press Enter. The row turns into "Ta bort priset från ... (...)?" with the cursor on **Avbryt**. Esc closes it. Open it again and click **Ja, ta bort**. The row disappears and you read "Priset är borttaget."

## Rename, archive, restore

9. Click **Byt namn**, type a new name, click **Spara namn**. You should read "Namnet är sparat." and the name changes. A name already used by another live ingredient gives "Du har redan en ingrediens med det namnet." at the name field.
10. Click **Arkivera**. You should read "Ingrediensen är arkiverad." and "Den här ingrediensen är arkiverad. Den syns inte i listan och går inte att sätta pris på.", the heading ends in "(Arkiverad)" and the price form is greyed out.
11. Click **Tillbaka till ingredienser**. The address ends in `?archived=1`, the box **Visa arkiverade** is ticked and the ingredient is shown dimmed with the tag **Arkiverad**. Untick the box: it disappears and `?archived=1` leaves the address.
12. *(optional)* Create a new live ingredient with the name of an archived one, open the archived one and click **Återställ**. The name field opens with the taken-name message. Type another name and click **Byt namn och återställ**. You should read "Ingrediensen är återställd."

## Other situations

13. *(optional, needs a second account)* Sign in as another user with another venue and open an address from the first venue. To get it, copy the address from the browser bar while signed in as the first user (it looks like `http://localhost:5173/v/…/ingredients`), then paste it after signing in as the second user. You should see "Vi hittar inte det du letar efter." with a link "Till startsidan", never the other venue's data.
14. Open a second tab on the app. Click **Logga ut** in tab A. In tab B, on an ingredient page, click **Arkivera**. Tab B should fall to the login page.
15. **Phone width:** press F12, click the device toolbar icon, choose 375 px wide. Repeat steps 6 to 11 quickly. Nothing should scroll sideways and buttons should be easy to hit. Note which screen if something is cut off.
16. Switch language (Svenska / English). All texts change; prices use a decimal comma in Swedish and a dot in English.

No cookie files are used, so there is nothing to delete afterwards.
