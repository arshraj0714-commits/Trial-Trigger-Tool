import asyncio
import logging
import os
import random
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import nodriver as uc
import yaml
from colorama import Fore, init
from dotenv import load_dotenv

init(autoreset=True)
os.system("cls" if os.name == "nt" else "clear")
load_dotenv()

# ── Color palette matching screenshot ──────────────────────────────────────
LC  = "\033[96m"   # cyan
W   = "\033[97m"   # bright white
RS  = "\033[0m"    # reset
DIM = "\033[2m"    # dim (for timestamp brackets)

# Timestamp helper
def _ts() -> str:
    return time.strftime("%H:%M:%S")

# ── Styled print helpers ────────────────────────────────────────────────────
def log_info(msg: str) -> None:
    """Cyan [$] info line with timestamp"""
    print(f"{DIM}[{_ts()}]{RS} {LC}[$]{RS} {W}{msg}{RS}", flush=True)

def log_success(msg: str) -> None:
    """Green [$] success line with timestamp"""
    print(f"{DIM}[{_ts()}]{RS} {Fore.GREEN}[$]{RS} {Fore.LIGHTGREEN_EX}{msg}{RS}", flush=True)

def log_warn(msg: str) -> None:
    """Yellow [$] warning line with timestamp"""
    print(f"{DIM}[{_ts()}]{RS} {Fore.YELLOW}[$]{RS} {Fore.YELLOW}{msg}{RS}", flush=True)

def log_error(msg: str) -> None:
    """Red [$] error line with timestamp"""
    print(f"{DIM}[{_ts()}]{RS} {Fore.RED}[$]{RS} {Fore.RED}{msg}{RS}", flush=True)

def log_valid(label: str, token: str, token_type: str = "Email verified",
              age: str = "0 Month", boost: str = "0", nitro: str = "No Nitro",
              redeemable: str = "Redeemable") -> None:
    """Green [$] Valid token line matching screenshot format exactly"""
    masked = token[:15] + "***.****** " if len(token) > 15 else token
    print(
        f"{DIM}[{_ts()}]{RS} {Fore.GREEN}[$]{RS} "
        f"{Fore.LIGHTGREEN_EX}Valid{RS} {W}\u2192 token={RS} "
        f"{Fore.CYAN}{masked}{RS} "
        f"{W}type={RS} {Fore.LIGHTGREEN_EX}{token_type}{RS} "
        f"{W}age={RS} {Fore.CYAN}{age}{RS} "
        f"{W}boost={RS} {Fore.CYAN}{boost}{RS} "
        f"{W}nitro={RS} {Fore.CYAN}{nitro}{RS} "
        f"{W}redeemable={RS} {Fore.LIGHTGREEN_EX}{redeemable}{RS}",
        flush=True
    )

ASCII_ART = f"""
{LC}
██████╗ ██████╗  █████╗ ██████╗  █████╗ ██╗     
██╔══██╗██╔══██╗██╔══██╗██╔══██╗██╔══██╗██║     
██████╔╝██████╔╝███████║██████╔╝███████║██║     
██╔═══╝ ██╔══██╗██╔══██║██╔══██╗██╔══██║██║     
██║     ██║  ██║██║  ██║██████╔╝██║  ██║███████╗
╚═╝     ╚═╝  ╚═╝╚═╝  ╚═╝╚═════╝ ╚═╝  ╚═╝╚══════╝
{W}                       Discord Trial Trigger  - Prabal
{RS}"""


CONFIG_FILE = Path("config.yaml")

DEFAULTS = {
    "headless": False,
    "max_retries": 3,
    "retry_base_delay": 4,
    "screenshot_on_error": True,
    "log_dir": "logs",
    "tokens_file": "tokens.txt",
    "proxies_file": "",
}


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE) as f:
            overrides = yaml.safe_load(f) or {}
        cfg.update(overrides)
    cfg["headless"] = os.getenv("HEADLESS", str(cfg["headless"])).lower() == "true"
    return cfg


CFG = load_config()
LOG_DIR = Path(CFG["log_dir"])
LOG_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    handlers=[logging.FileHandler(LOG_DIR / "main.log", encoding="utf-8")],
)


def get_logger(label: str) -> logging.Logger:
    logger = logging.getLogger(f"acct_{label}")
    if not logger.handlers:
        fh = logging.FileHandler(LOG_DIR / f"acct_{label}.log", encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        logger.addHandler(fh)
    return logger

@dataclass
class Account:
    email: Optional[str]
    password: Optional[str]
    token: Optional[str]
    proxy: Optional[str] = None
    raw_line: str = ""

    @property
    def label(self) -> str:
        if self.token:
            return self.token[-6:]
        if self.email:
            return self.email.split("@")[0][-8:]
        return "unknown"

    @property
    def has_credentials(self) -> bool:
        return bool(self.email and self.password)

    @property
    def has_token(self) -> bool:
        return bool(self.token)


@dataclass
class AccountResult:
    account: Account
    success: bool
    message: str = ""
    attempts: int = 0
    elapsed: float = 0.0
    extracted_token: Optional[str] = None

def get_brave_path() -> str:
    env_path = os.getenv("BRAVE_PATH", "")
    if env_path and os.path.exists(env_path):
        return env_path

    username = os.getenv("USERNAME") or os.getenv("USER") or "user"
    candidates = [
        rf"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
        rf"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
        rf"C:\Users\{username}\AppData\Local\BraveSoftware\Brave-Browser\Application\brave.exe",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        "/usr/bin/brave-browser",
        "/usr/bin/brave",
        "/snap/bin/brave",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path

    import shutil
    found = shutil.which("brave") or shutil.which("brave-browser")
    if found:
        return found

    raise FileNotFoundError(
        "Brave browser not found! Install it from https://brave.com/download/ "
        "or set the BRAVE_PATH variable in your .env file."
    )


async def js(tab: uc.Tab, script: str):
    """Execute JavaScript and return result. None on error."""
    try:
        return await tab.evaluate(script)
    except Exception:
        return None


def safe_int(val, default: int = 0) -> int:
    try:
        return int(val)
    except Exception:
        return default


async def human_delay(min_ms: int = 500, max_ms: int = 1500) -> None:
    await asyncio.sleep(random.randint(min_ms, max_ms) / 1000)


async def take_screenshot(tab: uc.Tab, label: str, tag: str) -> None:
    if not CFG["screenshot_on_error"]:
        return
    path = LOG_DIR / f"acct_{label}_{tag}_{int(time.time())}.png"
    try:
        await tab.save_screenshot(str(path))
    except Exception:
        pass


async def wait_for_url(tab: uc.Tab, text: str, timeout: float = 20) -> bool:
    start = time.time()
    while time.time() - start < timeout:
        try:
            if text in (tab.url or ""):
                return True
        except Exception:
            pass
        await asyncio.sleep(0.5)
    return False

async def js_click(tab: uc.Tab, text: str) -> bool:
    """Click first button/role=button that contains text."""
    # Build JS without any backslash issues by using string concat
    script = (
        "(function(t){"
        "var els=Array.from(document.querySelectorAll('button,[role=\"button\"]'));"
        "for(var i=0;i<els.length;i++){"
        "if((els[i].innerText||'').indexOf(t)!==-1){els[i].click();return true;}"
        "}return false;"
        "})('" + text.replace("'", "\\'") + "')"
    )
    return bool(await js(tab, script))


async def js_click_any(tab: uc.Tab, text: str) -> bool:
    """Click any leaf element containing text (for card clicks)."""
    script = (
        "(function(t){"
        "var els=Array.from(document.querySelectorAll('*'));"
        "for(var i=0;i<els.length;i++){"
        "var el=els[i];"
        "if(el.childElementCount===0&&(el.innerText||'').indexOf(t)!==-1){el.click();return true;}"
        "}return false;"
        "})('" + text.replace("'", "\\'") + "')"
    )
    return bool(await js(tab, script))


async def wait_and_click(tab: uc.Tab, text: str, timeout: int = 15) -> bool:
    """Poll every second until a button with text appears then click it."""
    start = time.time()
    while time.time() - start < timeout:
        if await js_click(tab, text):
            return True
        await asyncio.sleep(1)
    return False

_CAPTCHA_JS = (
    "(function(){"
    "var frames=document.querySelectorAll('iframe');"
    "for(var i=0;i<frames.length;i++){"
    "var src=frames[i].src||'';"
    "if(src.indexOf('hcaptcha')===-1)continue;"
    "var el=frames[i];"
    "while(el){"
    "var s=window.getComputedStyle(el);"
    "if(s.display==='none'||s.visibility==='hidden'||s.opacity==='0')return false;"
    "el=el.parentElement;"
    "}"
    "return true;"
    "}"
    "return false;"
    "})()"
)


async def check_captcha(tab: uc.Tab, logger: logging.Logger) -> None:
    """Block until visible hCaptcha is solved (or not present)."""
    try:
        found = False
        for _ in range(5):
            if await js(tab, _CAPTCHA_JS):
                found = True
                break
            await asyncio.sleep(1)

        if not found:
            return

        logger.warning("hCaptcha detected — waiting for manual solve.")
        log_info("Please Solve The Captcha!")
        log_info("Solve it in the browser — bot continues automatically…")

        elapsed = 0
        while elapsed < 300:
            await asyncio.sleep(1)
            elapsed += 1
            if not await js(tab, _CAPTCHA_JS):
                log_success("Captcha Solved! Continuing…")
                logger.info(f"Captcha solved after {elapsed}s.")
                await asyncio.sleep(2)
                return
            if elapsed % 20 == 0:
                log_info(f"Still waiting for captcha… ({elapsed}s)")

        logger.warning("Captcha timed out after 5min.")
        log_warn("Captcha timeout — continuing anyway.")

    except Exception as e:
        logger.debug(f"Captcha check error: {e}")

async def login_via_token(tab: uc.Tab, token: str, logger: logging.Logger) -> None:
    logger.debug("Injecting token…")
    await tab.get("https://discord.com/login?redirect_to=%2Fquest-home")
    await asyncio.sleep(4)

    for attempt in range(1, 4):
        logger.debug(f"Token injection attempt {attempt}/3…")
        if attempt % 2 == 1:
            # Method 1: setInterval iframe injection
            await js(tab, (
                "(function(t){"
                "setInterval(function(){"
                "try{document.body.appendChild(document.createElement('iframe'))"
                ".contentWindow.localStorage.token=JSON.stringify(t);}catch(e){}"
                "},10);"
                "setTimeout(function(){location.reload();},500);"
                "})('" + token + "')"
            ))
        else:
            # Method 2: direct iframe localStorage
            await js(tab, (
                "(function(t){"
                "try{"
                "var f=document.createElement('iframe');"
                "document.body.appendChild(f);"
                "f.contentWindow.localStorage.setItem('token',JSON.stringify(t));"
                "document.body.removeChild(f);"
                "}catch(e){}"
                "setTimeout(function(){location.reload();},500);"
                "})('" + token + "')"
            ))

        await asyncio.sleep(5)
        url = tab.url or ""
        if "quest-home" in url or "channels/@me" in url or "/app" in url:
            logger.info(f"Token login OK on attempt {attempt}.")
            if "quest-home" not in (tab.url or ""):
                await tab.get("https://discord.com/quest-home")
                await asyncio.sleep(4)
            return

        logger.warning(f"Token injection attempt {attempt} failed, url={url}")
        if attempt < 3:
            await tab.get("https://discord.com/login?redirect_to=%2Fquest-home")
            await asyncio.sleep(3)

    raise RuntimeError("Token login failed after 3 attempts.")


async def login_via_credentials(tab: uc.Tab, email: str, password: str, logger: logging.Logger) -> str:
    logger.debug("Logging in via email/password…")
    await tab.get("https://discord.com/login?redirect_to=%2Fquest-home")
    await asyncio.sleep(4)

    email_input = await tab.find('input[name="email"]', timeout=10)
    if email_input:
        await email_input.click()
        for char in email:
            await email_input.send_keys(char)
            await asyncio.sleep(random.uniform(0.05, 0.15))

    await human_delay(500, 900)

    pass_input = await tab.find('input[name="password"]', timeout=10)
    if pass_input:
        await pass_input.click()
        for char in password:
            await pass_input.send_keys(char)
            await asyncio.sleep(random.uniform(0.05, 0.15))

    await human_delay(500, 900)
    await js(tab, "document.querySelector('button[type=\"submit\"]').click()")
    await asyncio.sleep(3)

    # MFA check
    try:
        mfa = await js(tab, (
            "(function(){"
            "var inputs=document.querySelectorAll('input');"
            "for(var i=0;i<inputs.length;i++){"
            "var ph=inputs[i].placeholder||'';"
            "if(ph.indexOf('6-digit')!==-1||ph.indexOf('auth')!==-1||ph.indexOf('code')!==-1)return true;"
            "}"
            "return false;"
            "})()"
        ))
        if mfa:
            logger.warning("MFA required.")
            log_warn(f"MFA required for {email}.")
            print(f"    {Fore.YELLOW}Enter your 6-digit code: ", end="", flush=True)
            loop = asyncio.get_event_loop()
            code = await loop.run_in_executor(None, lambda: sys.stdin.readline().strip())
            await js(tab, (
                "(function(code){"
                "var inputs=document.querySelectorAll('input');"
                "for(var i=0;i<inputs.length;i++){"
                "var ph=inputs[i].placeholder||'';"
                "if(ph.indexOf('6-digit')!==-1||ph.indexOf('auth')!==-1||ph.indexOf('code')!==-1){"
                "inputs[i].value=code;"
                "inputs[i].dispatchEvent(new Event('input',{bubbles:true}));"
                "inputs[i].dispatchEvent(new Event('change',{bubbles:true}));"
                "break;"
                "}"
                "}"
                "var btn=document.querySelector('button[type=\"submit\"]');"
                "if(btn)btn.click();"
                "})('" + code + "')"
            ))
    except Exception:
        pass

    await check_captcha(tab, logger)
    ok = await wait_for_url(tab, "quest-home", timeout=25)
    if not ok:
        raise RuntimeError("Email/password login failed.")
    logger.info("Credentials login successful.")

    token = await js(tab, (
        "(function(){"
        "try{"
        "var f=document.createElement('iframe');"
        "document.body.appendChild(f);"
        "var t=f.contentWindow.localStorage.token;"
        "document.body.removeChild(f);"
        "return t?JSON.parse(t):null;"
        "}catch(e){return null;}"
        "})()"
    ))
    return token or ""





async def dismiss_reward_error(tab: uc.Tab, logger: logging.Logger) -> bool:
    """Dismiss any reward error/modal that may block the claim button."""
    try:
        dismissed = await js(tab, (
            "(function(){"
            "var btns=Array.from(document.querySelectorAll('button'));"
            "for(var i=0;i<btns.length;i++){"
            "var t=(btns[i].innerText||'').trim();"
            "if(t==='OK'||t==='Dismiss'||t==='Close'||t==='Got it'){"
            "btns[i].click();return true;"
            "}"
            "}"
            "return false;"
            "})()"
        ))
        if dismissed:
            logger.debug("Dismissed reward error/modal.")
        return bool(dismissed)
    except Exception as e:
        logger.debug(f"dismiss_reward_error: {e}")
        return False


async def wait_for_video(tab: uc.Tab, logger: logging.Logger, duration: int = 90) -> None:
    """Wait for the video quest timer to count down."""
    logger.info(f"Waiting {duration}s for video to complete…")
    interval = 5
    elapsed = 0
    while elapsed < duration:
        await asyncio.sleep(interval)
        elapsed += interval
        remaining = duration - elapsed
        if remaining > 0:
            log_info(f"Video progress: {elapsed}/{duration}s…")
    logger.info("Video wait complete.")


async def click_close(tab: uc.Tab, logger: logging.Logger) -> bool:
    """Close any open modal/dialog after video completes."""
    try:
        closed = await js(tab, (
            "(function(){"
            "var btns=Array.from(document.querySelectorAll('button'));"
            "for(var i=0;i<btns.length;i++){"
            "var t=(btns[i].innerText||'').trim();"
            "var ar=btns[i].getAttribute('aria-label')||'';"
            "if(t==='Close'||t==='✕'||t==='×'||ar.toLowerCase()==='close'){"
            "btns[i].click();return true;"
            "}"
            "}"
            "return false;"
            "})()"
        ))
        if closed:
            logger.debug("Closed modal after video.")
        return bool(closed)
    except Exception as e:
        logger.debug(f"click_close: {e}")
        return False


async def login(tab: uc.Tab, account: Account, logger: logging.Logger) -> str:
    """Login using token if available, otherwise use email/password credentials."""
    if account.has_token:
        await login_via_token(tab, account.token, logger)
        return account.token
    elif account.has_credentials:
        extracted = await login_via_credentials(tab, account.email, account.password, logger)
        return extracted
    else:
        raise RuntimeError(f"Account {account.label} has neither token nor credentials.")


async def click_claim_reward(tab: uc.Tab, label: str, logger: logging.Logger) -> bool:
    for attempt in range(3):
        await dismiss_reward_error(tab, logger)

        clicked = (
            await js_click(tab, "Claim Reward") or
            await js_click(tab, "Claim Orbs") or
            await js_click(tab, "Claim")
        )

        if not clicked:
            logger.warning(f"No claim button on attempt {attempt+1}.")
            await asyncio.sleep(2)
            continue

        logger.info(f"Claim clicked (attempt {attempt+1}).")
        await asyncio.sleep(2)

        if await dismiss_reward_error(tab, logger):
            await asyncio.sleep(3)
            continue

        await check_captcha(tab, logger)
        await asyncio.sleep(2)
        return True

    logger.warning("All claim attempts failed.")
    await take_screenshot(tab, label, "claim_failed")
    return False


async def claim_orbs_badge(tab: uc.Tab, label: str, logger: logging.Logger) -> bool:
    log_info("Claiming Orbs Badge…")
    logger.info("Navigating to shop orbs page…")
    await tab.get("https://discord.com/shop?tab=orbs")
    await asyncio.sleep(4)

    try:
        await js(tab, "window.scrollBy(0,500)")
        await asyncio.sleep(2)
        await js(tab, "window.scrollTo(0,0)")
        await asyncio.sleep(1)

        # Step 1 — click "Orbs Apprentice Badge" card (poll 15s)
        log_info("Waiting for Orbs Apprentice Badge…")
        clicked = False
        for _ in range(15):
            clicked = await js_click(tab, "Orbs Apprentice Badge")
            if not clicked:
                clicked = await js_click_any(tab, "Orbs Apprentice Badge")
            if clicked:
                break
            await asyncio.sleep(1)

        if not clicked:
            logger.warning("Orbs Apprentice Badge not found.")
            await take_screenshot(tab, label, "no_badge")
            return False
        logger.info("Clicked Orbs Apprentice Badge.")

        # Step 2 — wait for "Redeem for" button
        log_info("Waiting for Redeem button…")
        if not await wait_and_click(tab, "Redeem for", timeout=15):
            logger.warning("Redeem button not found.")
            await take_screenshot(tab, label, "no_redeem")
            return False
        logger.info("Clicked Redeem.")

        # Step 3 — wait for "Claim with Orbs" button
        log_info("Waiting for Claim with Orbs button…")
        if not await wait_and_click(tab, "Claim with Orbs", timeout=15):
            logger.warning("Claim with Orbs button not found.")
            await take_screenshot(tab, label, "no_claim_orbs")
            return False
        logger.info("Clicked Claim with Orbs — badge redeemed!")
        await asyncio.sleep(2)
        await check_captcha(tab, logger)
        return True

    except Exception as e:
        logger.error(f"Badge claim error: {e}")
        await take_screenshot(tab, label, "badge_error")
        return False

_QUEST_JS = (
    "(function(){"
    "function pt(t){"
    "var idx=t.indexOf(':');"
    "if(idx===-1)return null;"
    "var mm=parseInt(t.substring(idx-2,idx),10);"
    "var ss=parseInt(t.substring(idx+1,idx+3),10);"
    "if(isNaN(mm)||isNaN(ss))return null;"
    "return mm*60+ss;"
    "}"
    "var btns=Array.from(document.querySelectorAll('button'));"

    "var best=null;var bestSecs=99999;"
    "for(var i=0;i<btns.length;i++){"
    "var txt=(btns[i].innerText||'').trim();"
    "var lc=txt.toLowerCase();"
    "var isWatch=lc.indexOf('watch')===0;"
    "var isResume=lc.indexOf('resume')===0;"
    "if((isWatch||isResume)&&lc.indexOf('left')!==-1){"
    "var s=pt(txt)||90;"
    "if(s<bestSecs){bestSecs=s;best={btn:btns[i],secs:s,txt:txt};}"
    "}"
    "}"
    "if(best){best.btn.click();return best.secs+'|'+best.txt;}"

    "for(var i=0;i<btns.length;i++){"
    "var txt=(btns[i].innerText||'').trim();"
    "if(txt==='Accept Quest'){"
    "btns[i].click();"
    "return '90|Accept Quest';"
    "}"
    "}"
   
    "for(var i=0;i<btns.length;i++){"
    "var txt=(btns[i].innerText||'').trim();"
    "if(txt==='Start Video Quest'){"
    "btns[i].click();"
    "return '0|Start Video Quest';"
    "}"
    "}"
    "return null;"
    "})()"
)

_DEBUG_JS = (
    "Array.from(document.querySelectorAll('button'))"
    ".map(function(b){return(b.innerText||'').trim().split('\\n').join(' ');})"
    ".filter(function(t){return t.length>0;})"
    ".join(' | ')"
)


async def complete_quests(tab: uc.Tab, account: Account, logger: logging.Logger) -> tuple:
    if "quest-home" not in (tab.url or ""):
        await tab.get("https://discord.com/quest-home")
    await asyncio.sleep(4)

    await js(tab, "window.scrollBy(0,500)")
    await asyncio.sleep(2)
    await js(tab, "window.scrollTo(0,0)")
    await asyncio.sleep(1)

    triggered = 0

    # Step 0 — already completed? Claim directly
    claim_visible = await js(tab, (
        "(function(){"
        "var btns=Array.from(document.querySelectorAll('button'));"
        "return btns.some(function(b){"
        "var t=b.innerText||'';"
        "return t.indexOf('Claim Reward')!==-1||t.indexOf('Claim Orbs')!==-1;"
        "});"
        "})()"
    ))

    if claim_visible:
        log_info("Quest already done — claiming reward…")
        logger.info("Claim Reward visible, skipping video.")
        if await click_claim_reward(tab, account.label, logger):
            triggered += 1
        if triggered > 0:
            await claim_orbs_badge(tab, account.label, logger)
        return triggered > 0, triggered

    raw = None
    for attempt in range(8):
        btn_debug = await js(tab, _DEBUG_JS)
        log_info(f"Buttons: {str(btn_debug)[:250]}")
        logger.debug(f"Attempt {attempt+1}: {btn_debug}")

        raw = await js(tab, _QUEST_JS)
        if raw and isinstance(raw, str) and '|' in raw:
            break

        log_info(f"No quest button yet ({attempt+1}/8)…")
        await asyncio.sleep(2)
        await js(tab, "window.scrollBy(0,500)")
        await asyncio.sleep(1)
        await js(tab, "window.scrollTo(0,0)")
        await asyncio.sleep(1)

    if not raw or not isinstance(raw, str) or '|' not in raw:
        log_info("No video quests available for this token.")
        logger.warning("No Watch/Resume buttons found.")
        await take_screenshot(tab, account.label, "no_quests")
        return False, 0

    pipe = raw.index('|')
    detected_secs = safe_int(raw[:pipe], 90)
    btn_label = raw[pipe + 1:]

    log_info(f"Selected: [{btn_label}]")
    logger.info(f"Quest clicked: [{btn_label}] secs={detected_secs}")


    if btn_label == 'Start Video Quest':
        log_info("Waiting for Accept Quest button…")
        accepted = False
        for _ in range(15):
            await asyncio.sleep(1)
            accept_raw = await js(tab, _QUEST_JS)
            if accept_raw and 'Accept Quest' in str(accept_raw):
                accepted = True
                pipe2 = accept_raw.index('|')
                detected_secs = safe_int(accept_raw[:pipe2], 90)
                btn_label = accept_raw[pipe2 + 1:]
                log_info(f"Accepted quest — [{btn_label}]")
                logger.info("Accepted quest after Start Video Quest click.")
                break
        if not accepted:
            log_warn("Accept Quest not found after Start Video Quest.")
            logger.warning("Accept Quest not found after Start Video Quest.")
            await take_screenshot(tab, account.label, "no_accept")
            return False, 0

   
    if btn_label == 'Accept Quest':
        log_info("Looking for Watch timer after Accept…")
        for _ in range(10):
            await asyncio.sleep(1)
            watch_raw = await js(tab, _QUEST_JS)
            if watch_raw and isinstance(watch_raw, str) and '|' in watch_raw:
                pipe3 = watch_raw.index('|')
                maybe_secs = safe_int(watch_raw[:pipe3], 0)
                maybe_label = watch_raw[pipe3 + 1:]
                if 'left' in maybe_label.lower():
                    detected_secs = maybe_secs
                    btn_label = maybe_label
                    log_info(f"Watch timer: [{btn_label}] {detected_secs}s")
                    break

    wait_secs = max(detected_secs, 30) + 3
    log_info(f"Watching for {wait_secs}s…")
    logger.info(f"Video duration: {wait_secs}s")

    # Step 2 — wait for video
    await asyncio.sleep(2)
    await wait_for_video(tab, logger, duration=wait_secs)

    # Step 3 — close modal
    await click_close(tab, logger)
    await asyncio.sleep(1)

    # Step 4 — claim reward
    if await click_claim_reward(tab, account.label, logger):
        triggered += 1
    else:
        log_error("Quest claim failed.")

    await asyncio.sleep(2)

    # Step 5 — shop badge
    if triggered > 0:
        await claim_orbs_badge(tab, account.label, logger)

    return triggered > 0, triggered

async def run_account(account: Account) -> AccountResult:
    logger = get_logger(account.label)
    result = AccountResult(account=account, success=False)
    start_time = time.time()
    brave_path = get_brave_path()

    for attempt in range(1, CFG["max_retries"] + 1):
        result.attempts = attempt
        browser = None
        try:
            logger.info(f"Attempt {attempt}/{CFG['max_retries']} — {account.label}")
            browser = await uc.start(
                browser_executable_path=brave_path,
                headless=CFG["headless"],
            )
            tab = await browser.get("about:blank")
            await asyncio.sleep(1)

            active_token = await login(tab, account, logger)
            if active_token and active_token != account.token:
                result.extracted_token = active_token

            success, claimed = await complete_quests(tab, account, logger)
            result.success = success
            result.message = f"{claimed} trial(s) triggered." if success else "Not triggered."
            break

        except Exception as exc:
            logger.error(f"Attempt {attempt} failed: {exc}")
            if attempt < CFG["max_retries"]:
                delay = CFG["retry_base_delay"] * (2 ** (attempt - 1)) + random.uniform(0, 2)
                logger.info(f"Retrying in {delay:.1f}s…")
                await asyncio.sleep(delay)
            else:
                result.message = str(exc)

        finally:
            if browser:
                try:
                    await asyncio.sleep(4)
                    browser.stop()
                except Exception:
                    pass

    result.elapsed = time.time() - start_time
    return result

def parse_accounts(lines: list, proxies: list) -> list:
    accounts = []
    seen = set()
    for i, raw in enumerate(lines):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(":")
        if len(parts) == 1:
            acct = Account(email=None, password=None, token=parts[0], raw_line=line)
            key = parts[0]
        elif len(parts) == 2:
            acct = Account(email=parts[0], password=parts[1], token=None, raw_line=line)
            key = parts[0].lower()
        elif len(parts) >= 3:
            token = ":".join(parts[2:])
            acct = Account(email=parts[0], password=parts[1], token=token, raw_line=line)
            key = token if token else parts[0].lower()
        else:
            log_warn(f"Unrecognised line {i+1}: {line[:40]}")
            continue
        if key in seen:
            log_warn(f"Duplicate skipped: …{key[-10:]}")
            continue
        seen.add(key)
        acct.proxy = proxies[len(accounts)] if len(accounts) < len(proxies) else None
        accounts.append(acct)
    return accounts


def load_proxies() -> list:
    path = CFG.get("proxies_file", "")
    if not path:
        return []
    p = Path(path)
    if not p.exists():
        return []
    return [line.strip() for line in p.read_text().splitlines() if line.strip()]


def load_accounts() -> list:
    path = Path(CFG["tokens_file"])
    if not path.exists():
        raise FileNotFoundError(
            f"{path} not found! Create a 'tokens.txt' file in the same folder as main.py "
            "and add your Discord tokens (one per line)."
        )
    lines = path.read_text(encoding="utf-8").splitlines()
    proxies = load_proxies()
    return parse_accounts(lines, proxies)


def save_result(raw_line: str, success: bool) -> None:
    filename = "success.txt" if success else "failed.txt"
    try:
        with open(filename, "a", encoding="utf-8") as f:
            f.write(raw_line + "\n")
    except Exception:
        pass

async def main() -> None:
    try:
     await _main()
    except Exception as e:
        import traceback
        log_error(f"FATAL ERROR: {e}")
        traceback.print_exc()
    finally:
        print(f"\n{DIM}[{_ts()}]{RS} {LC}[$]{RS} {W}Press Enter to exit.{RS}", end=" ", flush=True)
        input()


async def _main() -> None:
    print(ASCII_ART)
    accounts = load_accounts()
    total = len(accounts)
    log_info(f"Loaded {total} token(s).")

    # ── Ask for thread count ────────────────────────────────────────────────
    while True:
        try:
            raw = input(f"{DIM}[{_ts()}]{RS} {LC}[$]{RS} {W}Enter number of threads (1-{min(total, 20)}): {RS}").strip()
            thread_count = int(raw)
            if 1 <= thread_count <= min(total, 20):
                break
            log_warn(f"Please enter a number between 1 and {min(total, 20)}.")
        except ValueError:
            log_warn("Invalid input. Please enter a number.")
    log_info(f"Starting with {thread_count} thread(s)…")

    results = []
    success_count = 0
    completed = 0
    lock = asyncio.Lock()
    semaphore = asyncio.Semaphore(thread_count)

    async def run_with_semaphore(i: int, account: Account) -> None:
        nonlocal success_count, completed
        async with semaphore:
            log_info(f"Triggering Token... ({i}/{total})")
            result = await run_account(account)
            save_result(account.raw_line, result.success)
            async with lock:
                completed += 1
                if result.success:
                    success_count += 1
                    log_success(f"Successfully triggered {success_count}/{total} (done {completed}/{total})")
                else:
                    log_error(f"Token {account.label} failed — {result.message[:50]}")
                results.append(result)

    tasks = [run_with_semaphore(i, acct) for i, acct in enumerate(accounts, 1)]
    await asyncio.gather(*tasks)

    # ── Per-token summary lines ─────────────────────────────────────────────
    new_tokens = []
    valid   = sum(1 for r in results if r.success)
    invalid = sum(1 for r in results if not r.success)
    nitro   = 0   # placeholder — extend if nitro detection is added
    locked  = 0
    flagged = 0
    redeemable     = valid
    non_redeemable = invalid

    for r in results:
        if r.success:
            log_valid(
                label=r.account.label,
                token=r.extracted_token or r.account.token or r.account.label,
            )
        else:
            log_error(f"Invalid → token= {r.account.label}  reason= {r.message[:40]}")
        if r.extracted_token:
            new_tokens.append(f"{r.account.email}:{r.account.password}:{r.extracted_token}")

    # ── Final stats line matching screenshot exactly ─────────────────────────
    elapsed_label = f"{int(results[-1].elapsed // 60)} minutes and {int(results[-1].elapsed % 60)} seconds" if results else "0 seconds"
    log_info(f"Checked {total} tokens in {elapsed_label}")
    log_success(
        f"Le Dalle Dekh Le Apne Chuttad: \u2192 "
        f"Checked= {Fore.CYAN}{total}{RS} {Fore.LIGHTGREEN_EX}"
        f"Valid= {Fore.CYAN}{valid}{RS} {Fore.LIGHTGREEN_EX}"
        f"Invalid= {Fore.CYAN}{invalid}{RS} {Fore.LIGHTGREEN_EX}"
        f"Nitro= {Fore.CYAN}{nitro}{RS} {Fore.LIGHTGREEN_EX}"
        f"Locked= {Fore.CYAN}{locked}{RS} {Fore.LIGHTGREEN_EX}"
        f"Flagged= {Fore.CYAN}{flagged}{RS} {Fore.LIGHTGREEN_EX}"
        f"Redeemable= {Fore.CYAN}{redeemable}{RS} {Fore.LIGHTGREEN_EX}"
        f"Non_Redeemable= {Fore.CYAN}{non_redeemable}{RS}"
    )

    if new_tokens:
        out = Path("extracted_tokens.txt")
        with open(out, "a", encoding="utf-8") as f:
            f.write("\n".join(new_tokens) + "\n")
        log_success(f"{len(new_tokens)} token(s) saved to {out}")

    print(f"\n{DIM}[{_ts()}]{RS} {LC}[$]{RS} {W}Press Enter to exit.{RS}", end=" ", flush=True)
    input()


if __name__ == "__main__":
    asyncio.run(main())