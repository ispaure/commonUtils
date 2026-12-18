"""UIKit delegates that receive invite URLs at launch and while the app is resident.

Import this module before ``UIApplicationMain`` and start the app with
``CUInviteAppDelegate`` (see ``native_build.install_apple_invites``).
"""

from rubicon.objc import ObjCInstance, objc_id, objc_method, send_super
from toga_iOS.app import PythonAppDelegate, PythonSceneDelegate

from .activation import receive_url


def open_contexts(contexts):
    if contexts and (context := contexts.anyObject()) is not None:
        receive_url(str(context.URL.absoluteString))


class CUInviteSceneDelegate(PythonSceneDelegate):
    @objc_method
    def scene_willConnectToSession_options_(self, scene, session, options) -> None:
        send_super(__class__, self, "scene:willConnectToSession:options:", scene, session, options,
                   restype=None, argtypes=[objc_id, objc_id, objc_id])
        open_contexts(options.URLContexts)

    @objc_method
    def scene_openURLContexts_(self, scene, contexts) -> None:
        open_contexts(contexts)


class CUInviteAppDelegate(PythonAppDelegate):
    @objc_method
    def application_configurationForConnectingSceneSession_options_(self, application, session, options):
        config = ObjCInstance(send_super(
            __class__, self, "application:configurationForConnectingSceneSession:options:",
            application, session, options, restype=objc_id, argtypes=[objc_id, objc_id, objc_id]))
        config.delegateClass = CUInviteSceneDelegate
        return config
