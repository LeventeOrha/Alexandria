import webview
import tkinter as tk
from tkinter import filedialog
import os
from dataclasses import asdict
import yaml
import json
from datetime import date, datetime
import sqlite3
import shutil
import os
from google.genai import errors

from alexandria.data import Book, Database
import alexandria.utils as au
from alexandria.searchGoogle import Google
from alexandria.searchMoly import Moly
from alexandria.searchOLibrary import OpenLibrary
from alexandria.decorators import error_handler_class, error_handler
from alexandria.ai import AI
import alexandria.categories as acats

@error_handler_class
class Shelves:
    def __init__(self, source: str):
        self.source = source

        self.createTable()

    def createTable(self):
        """
        Create an empty shelf storage
        """
        conn = sqlite3.connect(self.source)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        cur.execute("""
        CREATE TABLE IF NOT EXISTS shelves (
            ID TEXT PRIMARY KEY,
            shelf TEXT,
            direction INT
        )
        """)

        conn.commit()
        conn.close()
        
    def listShelf(self, shelf: str) -> list[dict]:
        """
        Get full data of books that are on this shelf,
        including their directional data (spine (0) or cover (1))
        """
        conn = sqlite3.connect(self.source)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        cur.execute(
            """
            SELECT books.ID, books.title, books.color, books.img, shelves.direction, shelves.shelf
            FROM shelves
            JOIN books ON books.ID = shelves.ID
            WHERE shelves.shelf LIKE LOWER(?)
            """,
            (shelf,)
        )

        rows = cur.fetchall()
        data = [dict(row) for row in rows]

        conn.close()

        return data

    def saveShelf(self, data: list):
        """
        Save a shelf's data
        """
        conn = sqlite3.connect(self.source)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        cur.executemany("""
            INSERT INTO shelves (ID, shelf, direction)
            VALUES (:ID, :shelf, :direction)
            ON CONFLICT(ID) DO UPDATE SET
                shelf = excluded.shelf,
                direction = excluded.direction
        """, data)

        conn.commit()
        conn.close()

    def syncShelf(self, shelf: str, data: list[dict]) -> None:
        """
        Synchronize a shelf's stored books with its current books.
        """
        conn = sqlite3.connect(self.source)
        conn.row_factory = sqlite3.Row
        cur = conn.cursor()

        try:
            cur.execute(
                "SELECT ID FROM shelves WHERE LOWER(shelf) = LOWER(?)",
                (shelf,)
            )
            existing_ids = {row["ID"] for row in cur.fetchall()}
            current_ids = {item["ID"] for item in data}

            cur.executemany(
                "DELETE FROM shelves WHERE ID = ? AND LOWER(shelf) = LOWER(?)",
                ((ID, shelf) for ID in existing_ids - current_ids)
            )
            cur.executemany("""
                INSERT INTO shelves (ID, shelf, direction)
                VALUES (:ID, :shelf, :direction)
                ON CONFLICT(ID) DO UPDATE SET
                    shelf = excluded.shelf,
                    direction = excluded.direction
            """, data)

            conn.commit()
        finally:
            conn.close()

@error_handler_class
class API:
    def __init__(self, params: dict):
        """
        Create a new Graphical User Interface using libary
        Also setting up things if newly installed
        """
        # Get screen width and height (for placing and sizing later)
        root = tk.Tk()
        self.screen_width = root.winfo_screenwidth()
        self.screen_height = root.winfo_screenheight()
        root.destroy()

        # Read in parameter files
        self.params = params
        self.ai_settings = au.readSettings(params["AI_settings"])

        # Read in text file
        text = self.readYML(params["GUI_text_file"])
        self.text = text[params["Language"]]
        self.settings_options = text["Options"]

        # Creating sub-classes (database, searches)
        self.db = Database(params["datafile"])
        self.shelves = Shelves(params["datafile"])
        self.moly = Moly(self.db)
        self.ol = OpenLibrary(self.db)

        # Create the logs folder just in case (if new user)
        if self.db.is_new:
            os.mkdir("./logs")

        # Default holders for easier handling
        self.api_keys = {}
        self.gb = None
        self.ai = None

        # Check out if the API key file is found
        if os.path.exists(params["API_file"]):
           # Then create Google Books and Gemini
           self.setUpWithKeys() 

    def readYML(self, file: str) -> dict[str]:
        """
        Reading a .yml/.yaml file
        """
        with open(file, 'rt', encoding="utf-8") as inp:
            text = yaml.safe_load(inp)
        return text

    def setUpWithKeys(self):
        """
        Set up Google Books API and AI agent when there are actual keys
        """
        # Read in keys
        self.api_keys = au.readSettings(self.params["API_file"])

        # Create Google Books API
        self.gb = Google(self.api_keys["GB_API"], self.db)

        # Create AI agent (Gemini throws error if there is no key) -> No error message, simply the chat is not working
        try:
            self.ai = AI(self.api_keys, self.params["Gemini_model"], self.params["Gemini_daily_limit"], self.ai_settings, self.db)
        except:
            pass

    def isNewUser(self) -> bool:
        """
        Check out if this is a new user or not
        """
        return self.db.is_new

    def searchIn(self, key: str, value: str) -> list[dict[str, str]]:
        """
        Search inside the database, based on any key and value pair
        """
        books = self.db.searchBy(key, value)
        for i in range(len(books)):
            books[i] = asdict(books[i])
        return books

    def searchOut(self, title: str, author: str, lang: str) -> list[dict[str, str]]:
        """
        Search a new book online
        """
        if False: # lang == "hu"
            books = self.moly.searchBook(title, author)
        else:
            books = None
            if self.gb is not None:
                books = self.gb.searchBook(title, author, lang)

            if books is None:
                books = self.ol.searchBook(title, author, lang)
        return books

    def searchByID(self, ID: str) -> dict[str]:
        """
        Get details of a single book already in the database
        """
        if "moly" in ID:
            book = self.moly.searchByID(ID)
        elif "OL" in ID:
            book = self.ol.searchByID(ID)
        elif "MY" in ID:
            book = self.db.searchBy("ID", ID)[0]
            book = asdict(book)
            book["abs"] = "No abstract found."
        else:
            book = self.gb.searchByID(ID)
        return book

    def getCategories(self) -> dict[str]:
        """
        Get all categories in (code name) : (name in selected language) format
        """
        categories = acats.readCategories()["categories"]
        cats = {}

        lang = self.params["Language"]

        for key in categories:
            cats[key] = categories[key][lang]

        return cats

    def getShelves(self) -> list[str]:
        """
        Get all shelves, and add the pre-defined ones if needed
        """
        shelves = self.db.getShelves()

        if self.params["Pre-defined_shelves"]:
            pre_defined_shelves = ["Finished", "Reading", "To read", "Owned", "To buy"]

            shelves = list(set(shelves + pre_defined_shelves))

        return shelves

    def addBooks(self, ids: list[str], shelf: str, imgs: list[str]) -> None:
        """
        Add new books to the database

        Parameters
        ----------
        ids: `list[str]`
            IDs of the books to be added
        shelf: `str`
            Shelf to place these books on
        """
        books = []
        for i in range(len(ids)):
            ID = ids[i]
            img = imgs[i]
            if "moly" in ID:
                book = self.moly.createBook(ID, shelf, img)
            elif "OL" in ID:
                book = self.ol.createBook(ID, shelf)
            else:
                book = self.gb.createBook(ID, shelf)
            books.append(book)
        self.db.addBooks(books)
        return
    
    def saveBook(self, b: dict[str]) -> None:
        """
        Update a book's data
        """

        book = {
            "title": b["title"],
            "author": b["author"],
            "date": b["date"],
            "img": b["img"],
            "ID": b["ID"],
            "category": b["category"],
            "color": b["color"],
            "shelf": b["shelf"],
            "start": b["start"],
            "end": b["end"]
        }

        book = Book(**book)

        self.db.updateBook(book)
        return

    def deleteBook(self, book: dict[str]) -> None:
        """
        Delete a book
        """
        return self.db.removeBook(book["ID"])

    def getAIMessage(self, user_message: str) -> str:
        """
        Send and recieve a message to the AI assistant
        """
        save_name = f"./logs/{datetime.now().strftime('%Y%m%d_%H%M%S')}.yaml"
        if hasattr(self, "ai") is False:
            return self.text["AiMessages"]["NoAIConnection"]
        if "/save" in user_message:
            self.ai.saveChat(save_name)
            return self.text["AiMessages"]["SuccesfulChatSave"] + save_name
        try:
            response = self.ai.generateResponse(user_message)
            return response
        except OverflowError:
            return self.text["AiMessages"]["TooManyToolCalls"]
        except RuntimeError as e:
            if "limit" in str(e):
                return self.text["AiMessages"]["LimitReached"]
        except errors.APIError:
            self.ai.saveChat(save_name)
            return self.text["AiMessages"]["FailedAIMessage"]
        except Exception:
            return self.text["AiMessages"]["OtherErrorHappened"]

    def getAIUseage(self) -> float:
        """
        Get how much (percentage) did the user use from the daily limit
        """
        if hasattr(self, "ai") is False:
            return 0
        perc = self.ai.n_requests / self.params["Gemini_daily_limit"] * 100
        return perc

    def getSettings(self) -> tuple[dict[str], dict[str]]:
        """
        Get the current settings of the system

        Returns
        -------
        params: `dict[str]`
            Current, overall settings of the system
        keys: `dict[str]`
            Options for the different settings
        """
        params = self.params.copy()
        params["GBooksAPIkey"] = self.api_keys.get("GB_API", "")
        params["GeminiAPI"] = self.api_keys.get("Gemini_API", "")

        return params, self.settings_options

    def getText(self, lang: str) -> dict[str]:
        """
        Read in the given language text
        """
        return self.text

    def saveSettings(self, params: dict) -> None:
        """
        Save the new settings
        """
        # Merge the two params dict, fusing the new info into the old - discarding new keys
        for key in self.params.keys() & params.keys():
            self.params[key] = params[key]

        # Save API keys - escape them if needed
        self.api_keys["GB_API"] = params.get("GBooksAPIkey", "")
        self.api_keys["Gemini_API"] = params.get("GeminiAPI", "")

        # Write them out into the file
        with open(self.params["API_file"], "wt", encoding="utf-8") as out:
            json.dump(self.api_keys, out, ensure_ascii=False, indent=4)

        # Save the parameters
        au.writeSettings(self.params)

        # Set up the Google books and AI if not existing
        if (self.gb is None) and (self.ai is None):
            self.setUpWithKeys()
        return

    def exportLibrary(self) -> str:
        """
        Ask user for a file to SAVE the library into and save it
        """
        root = tk.Tk()
        root.withdraw() # Hide the main window

        filePath = filedialog.asksaveasfilename(
            title = self.text["exportLibraryTo"],
            defaultextension = ".csv",
            filetypes = [
                ("CSV files", "*.csv"),
                ("YAML files", "*.yaml")
            ]
        )
        root.destroy() # close tkinter

        # File extension given by user
        ext = filePath.rsplit(".", 1)[1]

        if ext == "csv":
            self.db.exportCSV(filePath)
        elif ext == "yaml":
            self.db.exportYML(filePath)
        else:
            return self.text["failedExport"]
        return self.text["successfulExport"]

    def importLibrary(self) -> str:
        """
        Ask user for input file and read in library
        """
        root = tk.Tk()
        root.withdraw() # Hide the main window

        filePath = filedialog.askopenfilename(
            title = self.text["importLibraryFrom"],
            filetypes = [
                ("CSV files", "*.csv"),
                ("All files", "*.*")
            ]
        )
        root.destroy() # close tkinter

        # Check file extension
        if filePath.rsplit(".", 1)[1] == "csv":
            self.db.importCSV(filePath)
            return self.text["successfulImport"]
        return self.text["failedImport"]

    def backgroundChange(self) -> str:
        """
        Ask a user for an image file as a background, returning filename
        """
        root = tk.Tk()
        root.withdraw() # Hide the main window

        filePath = filedialog.askopenfilename(
            title = self.text["backgroundImage"],
            filetypes = [
                ("JPG files", "*.jpg"),
                ("PNG files", "*.png"),
                ("JPEG files", "*.jpeg"),
                ("SVG files", "*.svg")
            ]
        )
        root.destroy() # close tkinter

        with open("background.log", "wt") as out:
            out.write(f"File path given: {filePath}\n")

            # Check file extension
            if filePath.rsplit(".", 1)[1].lower() in ["png", "jpg", "jpeg", "svg"]:
                out.write(f"shutil.copy: {shutil.copy}\n")
                out.write(f"os.path.basename: {os.path.basename}\n")
                out.write(f"cwd: {os.getcwd()}\n")

                destination_folder = os.path.abspath("./src/ui/images")

                # Copy the file in the images folder
                try:
                    dest = shutil.copy(filePath, destination_folder)
                    out.write(f"Shutil return: {dest}")
                except shutil.SameFileError:
                    pass
                except Exception as e:
                    out.write(f"Error occured:\n{e}\n\n")

                out.write(f"Designated folder now contains: {os.listdir(destination_folder)}\n")
                # Extract the filename itself
                fileName = os.path.basename(filePath)
                out.write(f"Basename repr: {repr(fileName)}\n")
                out.write(f"Basename: {fileName}\n")

                # Save the file's NAME and return it
                self.params["background"] = fileName
                return fileName

    def getHistory(self) -> list[dict[str, str]]:
        """
        From all the books, filter out where there is "start", and set empty end to today
        """
        today = date.today().isoformat()

        books = self.db.getAllBooks()

        result = []

        for book in books:
            if book.start == "---":
                continue
            if book.end == "---":
                book.end = today
            result.append(asdict(book))

        return result

    def listShelf(self, shelf: str) -> list[dict[str]]:
        """
        Get full data of books that are on this shelf,
        including their directional data (spine (0) or cover (1))
        """
        books = self.shelves.listShelf(shelf)
        
        return books

    def updateShelf(self, shelf: str) -> None:
        """
        Update the shelves database, from the actual database
        """
        books = self.searchIn("shelf", shelf)
        saved = self.shelves.listShelf(shelf)

        # Get the IDs from the database
        books_ids = [item["ID"] for item in books]

        # Remove non-existent elements from the shelves
        saved = [item for item in saved if item["ID"] in books_ids]

        # Get the common IDs out
        shelf_ids = [item["ID"] for item in saved]

        # Add new item from the database
        for item in books:
            if item["ID"] not in shelf_ids:
                saved.append({
                    "ID": item["ID"],
                    "shelf": shelf,
                    "direction": 0
                })
        self.shelves.syncShelf(shelf, saved)

    def rotateBook(self, shelf: str, ID: str) -> None:
        """
        Rotate a book - toggle direction
        """
        books = self.shelves.listShelf(shelf)
        for book in books:
            if book["ID"] == ID:
                book["direction"] = 1 - book["direction"] # Toggle the value
            book["shelf"] = shelf
        self.shelves.saveShelf(books)

@error_handler
def main(params: dict, debug: bool = False):
    api = API(params)

    window = webview.create_window(
        "Alexandria", "./src/ui/index.html",
        width = api.screen_width * 0.8,
        height = api.screen_height * 0.8,
        x = (api.screen_width - api.screen_width * 0.8) // 2,
        y = (api.screen_height - api.screen_height * 0.8) // 2,
        js_api = api
    )

    webview.start(debug=debug) # For debugging tools