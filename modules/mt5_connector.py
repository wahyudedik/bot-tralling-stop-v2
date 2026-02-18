
import os
import time
import subprocess
from typing import Optional
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.common.action_chains import ActionChains
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.chrome.service import Service

class MT5WebConnector:
    def __init__(self, chrome_profile_path: Optional[str] = None, headless: bool = False):
        self.chrome_profile_path = chrome_profile_path
        self.headless = headless
        self.url = "https://web.metatrader.app/terminal?lang=en"
        self.driver = self._init_driver()
        self.wait = WebDriverWait(self.driver, 20)
        self.short_wait = WebDriverWait(self.driver, 3)

    def _init_driver(self):
        opts = Options()
        if self.chrome_profile_path:
            try:
                os.makedirs(self.chrome_profile_path, exist_ok=True)
            except Exception:
                pass
            opts.add_argument(f"user-data-dir={os.path.abspath(self.chrome_profile_path)}")
            opts.add_argument("profile-directory=Default")
        
        if self.headless:
            opts.add_argument("--headless=new")
        
        # Robust options for Windows and Profile isolation
        opts.add_argument("--disable-gpu")
        opts.add_argument("--no-sandbox")
        opts.add_argument("--disable-dev-shm-usage")
        opts.add_argument("--disable-notifications")
        opts.add_argument("--remote-allow-origins=*")
        opts.add_argument("--log-level=3")
        opts.add_experimental_option("excludeSwitches", ["enable-logging", "enable-automation"])
        opts.add_experimental_option("useAutomationExtension", False)
        
        # Kill any existing chrome processes that might lock the profile
        try:
            os.system("taskkill /f /im chrome.exe /t >nul 2>&1")
            time.sleep(1)
        except:
            pass
        
        try:
            from webdriver_manager.chrome import ChromeDriverManager
            driver_path = ChromeDriverManager().install()
            
            # Using service to properly handle the executable path in Selenium 3/4 bridge
            from selenium.webdriver.chrome.service import Service
            service = Service(driver_path)
            try:
                service.creation_flags = 0x00000200 # CREATE_NO_WINDOW
            except:
                pass
                
            return webdriver.Chrome(executable_path=driver_path, options=opts)
        except Exception as e:
            print(f"[DEBUG] WebDriver init failed: {e}. Trying absolute minimal init...")
            # Remove profile if it's causing the crash
            opts = Options()
            if self.headless: opts.add_argument("--headless=new")
            opts.add_argument("--remote-allow-origins=*")
            return webdriver.Chrome(options=opts)

    def is_driver_alive(self):
        try:
            self.driver.title
            return True
        except Exception:
            return False

    def close(self):
        try:
            self.driver.quit()
        except Exception:
            pass

    def open_terminal(self):
        print(f"[DEBUG] Opening terminal URL: {self.url}")
        try:
            self.driver.get(self.url)
        except Exception as e:
            print(f"[ERROR] Failed to load URL: {e}")
            return

        print("[DEBUG] URL loaded. Waiting for body...")
        try:
            self.wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
        except Exception as e:
            print(f"[ERROR] Body not found: {e}")
            return
        
        time.sleep(10) # Wait for MT5 Web load
        self.handle_one_click_disclaimer()
        self._close_popups()
        
        print("[DEBUG] Waiting for terminal UI elements...")
        try:
            self.wait.until(
                EC.presence_of_element_located(
                    (By.XPATH, "//*[contains(text(), 'Balance') or contains(text(), 'Trade') or contains(@class, 'marketwatch')]")
                )
            )
            print("[DEBUG] Terminal UI detected.")
        except Exception:
            if "WebTerminal" in self.driver.page_source:
                print("[DEBUG] 'WebTerminal' found in source. Proceeding.")
            else:
                print("[WARNING] UI not detected.")

        time.sleep(2)
        self._inject_smart_tracker()

    def _close_popups(self):
        popup_selectors = [
            "//button[contains(text(),'Accept')]",
            "//button[contains(text(),'Close')]",
            "//div[contains(@class,'close-button')]",
            "//button[contains(text(),'Got it')]",
            "//button[contains(text(),'Later')]",
            "//div[contains(@class,'modal')]//button"
        ]
        for xp in popup_selectors:
            try:
                els = self.driver.find_elements(By.XPATH, xp)
                for el in els:
                    if el.is_displayed():
                        el.click()
            except: pass

    def handle_one_click_disclaimer(self):
        try:
            # Detect disclaimer dialog
            disclaimer_xpath = "//div[contains(@class, 'dialog')]//*[contains(text(), 'One Click Trading')] | //div[contains(@class, 'modal')]//*[contains(text(), 'One Click Trading')]"
            dialogs = self.driver.find_elements(By.XPATH, disclaimer_xpath)
            if dialogs:
                print("[INFO] One Click Trading disclaimer detected. Accepting...")
                
                # 1. Try to find and click the checkbox (I Accept these Terms and Conditions)
                checkbox_selectors = [
                    "input[type='checkbox']",
                    "div[role='checkbox']",
                    "*[class*='checkbox']",
                    "//*[contains(text(), 'I Accept')]/preceding-sibling::input",
                    "//*[contains(text(), 'terms')]/..//input"
                ]
                
                for sel in checkbox_selectors:
                    try:
                        if sel.startswith("//"):
                            els = self.driver.find_elements(By.XPATH, sel)
                        else:
                            els = self.driver.find_elements(By.CSS_SELECTOR, sel)
                        
                        for cb in els:
                            if cb.is_displayed():
                                self.driver.execute_script("arguments[0].click();", cb)
                    except: pass

                time.sleep(0.5)
                
                # 2. Try to find and click 'OK' or 'Accept' button
                btn_selectors = [
                    "button",
                    "div[role='button']",
                    ".button"
                ]
                for sel in btn_selectors:
                    try:
                        btns = self.driver.find_elements(By.CSS_SELECTOR, sel)
                        for btn in btns:
                            txt = btn.text.lower()
                            if btn.is_displayed() and ( "accept" in txt or "ok" in txt or "setuju" in txt ):
                                self.driver.execute_script("arguments[0].click();", btn)
                                print("[INFO] One Click Trading accepted.")
                                return True
                    except: pass
            return False
        except Exception as e:
            print(f"[DEBUG] Error handling disclaimer: {e}")
            return False

    def login(self, login: Optional[str], password: Optional[str], server: Optional[str]):
        if not login: return
        try: self.click_by_text("Connect to account")
        except: pass
        
        if login: self.input_by_label("Login", login)
        if password: self.input_by_label("Password", password)
        if server: 
            try: self.input_by_label("Server", server)
            except: pass
            
        try: self.click_by_text("Connect to account")
        except: pass
        
        try:
            self.wait.until(EC.presence_of_element_located((By.XPATH, "(//*[contains(normalize-space(text()), 'New order')])")))
        except: pass

    # --- Helper Methods ---

    def click_by_text(self, text: str):
        el = self.wait.until(EC.element_to_be_clickable((By.XPATH, f"//*[contains(normalize-space(text()), '{text}')]")))
        el.click()

    def js_click_by_text(self, text: str) -> bool:
        script = """
            var text = arguments[0];
            var btns = document.querySelectorAll('button');
            for (var i = 0; i < btns.length; i++) {
                if (btns[i].innerText.trim() === text && btns[i].offsetHeight > 0) {
                    btns[i].click(); return true;
                }
            }
            var xpath = "//*[contains(text(), '" + text + "')]";
            var result = document.evaluate(xpath, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null);
            if (result.singleNodeValue) {
                result.singleNodeValue.click(); return true;
            }
            return false;
        """
        try: return self.driver.execute_script(script, text)
        except: return False

    def click_any(self, xpaths, timeout: int = 20):
        wait = self.wait if timeout == 20 else WebDriverWait(self.driver, timeout)
        for xp in xpaths:
            try:
                el = wait.until(EC.presence_of_element_located((By.XPATH, xp)))
                try: self.driver.execute_script("arguments[0].click();", el)
                except: el.click()
                return True
            except: continue
        return False

    def input_by_label(self, label_text: str, value: str, timeout: int = 10):
        wait = self.wait if timeout == 20 else WebDriverWait(self.driver, timeout)
        xpaths = [
            f"//label[contains(normalize-space(.), '{label_text}')]/following::input[1]",
            f"//input[@aria-label='{label_text}']",
            f"//input[@placeholder='{label_text}']"
        ]
        for xp in xpaths:
            try:
                el = wait.until(EC.presence_of_element_located((By.XPATH, xp)))
                el.clear()
                el.send_keys(str(value))
                return
            except: continue

    def _inject_smart_tracker(self):
        script = """
            if (window.smartTrackerInjected) return;
            window.smartTrackerInjected = true;
            window.uiEventsQueue = [];
            
            function logEvent(type, el, actionData = null) {
                window.uiEventsQueue.push({
                    type: type, tag: el.tagName, id: el.id, 
                    text: (el.innerText || '').substring(0, 50),
                    timestamp: new Date().toISOString()
                });
            }
            document.addEventListener('click', function(e) { logEvent('click', e.target); }, true);
        """
        try: self.driver.execute_script(script)
        except: pass

    def get_tracker_events(self):
        try:
            return self.driver.execute_script("var q = window.uiEventsQueue || []; window.uiEventsQueue = []; return q;")
        except: return []
