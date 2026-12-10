"""macOS app shell: a Dock icon and a menu around the local server.

macOS does not start a second copy of an app that is already running. It only sends a "reopen" event to the
running one. This shell answers that event, and a click on the Dock icon, by opening the page again.
"""
import threading
import webbrowser

import objc
from AppKit import NSApplication, NSApplicationActivationPolicyRegular, NSMenu, NSMenuItem, NSTerminateNow
from Foundation import NSObject
from PyObjCTools import AppHelper


class Delegate(NSObject):
    def initWithServer_url_openBrowser_(self, httpd, url, open_browser):
        self = objc.super(Delegate, self).init()
        self.httpd, self.url, self.open_browser = httpd, url, open_browser
        return self

    def applicationDidFinishLaunching_(self, _):
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        if self.open_browser:
            webbrowser.open(self.url)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _, __):
        print("Reopened: opening", self.url, flush=True)
        webbrowser.open(self.url)
        return False

    def applicationDockMenu_(self, _):
        menu = NSMenu.alloc().init()
        menu.addItemWithTitle_action_keyEquivalent_("Open Patty Annotator Page", "openPage:", "")
        return menu

    def openPage_(self, _):
        webbrowser.open(self.url)

    def applicationShouldTerminate_(self, _):
        print("Quitting", flush=True)
        self.httpd.shutdown()
        return NSTerminateNow


def _menu_bar():
    bar = NSMenu.alloc().init()
    item = NSMenuItem.alloc().init()
    bar.addItem_(item)
    menu = NSMenu.alloc().initWithTitle_("Patty Annotator")
    menu.addItemWithTitle_action_keyEquivalent_("Open Patty Annotator Page", "openPage:", "o")
    menu.addItem_(NSMenuItem.separatorItem())
    menu.addItemWithTitle_action_keyEquivalent_("Quit Patty Annotator", "terminate:", "q")
    item.setSubmenu_(menu)
    return bar


def run(httpd, app, url, open_browser=True):
    """Runs the Cocoa event loop until the user quits from the menu, the Dock, or the page."""
    ns_app = NSApplication.sharedApplication()
    ns_app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    delegate = Delegate.alloc().initWithServer_url_openBrowser_(httpd, url, open_browser)
    ns_app.setDelegate_(delegate)
    ns_app.setMainMenu_(_menu_bar())
    # The page's Quit button arrives on a server thread; Cocoa must quit from the main thread.
    app.on_quit = lambda: AppHelper.callAfter(ns_app.terminate_, None)
    AppHelper.runEventLoop(installInterrupt=True)
