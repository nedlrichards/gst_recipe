from conan import ConanFile
from conan.tools.meson import Meson, MesonToolchain
from conan.tools.layout import basic_layout
from conan.tools.env import VirtualBuildEnv
from conan.errors import ConanInvalidConfiguration
from conan.tools.microsoft import msvc_runtime_flag
from conan.tools.files import get, copy, rmdir, rm, patch, chdir
from conan.tools.scm import Version
from conan.tools.gnu import PkgConfigDeps
from conan.tools.build import cross_building
import glob
import os
import shutil


class GStPluginsBadConan(ConanFile):
    package_type = "library"
    name = "gst-plugins-bad"
    description = "GStreamer is a development framework for creating applications like media players, video editors, " \
                  "streaming media broadcasters and so on"
    topics = ("gstreamer", "multimedia", "video", "audio", "broadcasting", "framework", "media")
    url = "https://github.com/conan-io/conan-center-index"
    homepage = "https://gstreamer.freedesktop.org/"
    license = "GPL-2.0-only"
    settings = "os", "arch", "compiler", "build_type"
    options = {
        "shared": [True, False],
        "fPIC": [True, False],
        "with_introspection": [True, False],
        "with_vaapi": [True, False],
        }
    default_options = {
        "shared": False,
        "fPIC": True,
        "with_introspection": False,
        "with_vaapi": True,
        }

    exports_sources = ["patches/*.patch"]

    generators = "PkgConfigDeps"

    def validate(self):
        if self.options.shared != self.dependencies["gstreamer"].options.get_safe("shared") or \
            self.options.shared != self.dependencies["glib"].options.get_safe("shared") or \
            self.options.shared != self.dependencies["gst-plugins-base"].options.get_safe("shared"):
                # https://gitlab.freedesktop.org/gstreamer/gst-build/-/issues/133
                raise ConanInvalidConfiguration("GLib, GStreamer and GstPlugins must be either all shared, or all static")
        if Version(self.version) >= "1.18.2" and\
           self.settings.compiler == "gcc" and\
           Version(self.settings.compiler.version) < "5":
            raise ConanInvalidConfiguration(
                "gst-plugins-bad %s does not support gcc older than 5" % self.version
            )
        if self.options.shared and str(msvc_runtime_flag(self)).startswith("MT"):
            raise ConanInvalidConfiguration('shared build with static runtime is not supported due to the FlsAlloc limit')

    def configure(self):
        if self.options.shared:
            del self.options.fPIC
        del self.settings.compiler.libcxx
        del self.settings.compiler.cppstd

    def config_options(self):
        if self.settings.os == 'Windows':
            del self.options.fPIC

        if self.settings.os != "Linux":
            del self.options.with_vaapi

    def requirements(self):
        self.requires("glib/2.74.0@#4")
        self.requires("gstreamer/1.19.1")
        self.requires("gst-plugins-base/1.19.1")
        if self.options.get_safe("with_vaapi"):
            self.requires("vaapi/system")

    def build_requirements(self):
        self.tool_requires("meson/0.62.2")
        self.tool_requires("pkgconf/1.9.3")
        if self.settings.os == 'Windows':
            self.tool_requires("winflexbison/2.5.24")
        else:
            self.tool_requires("bison/3.7.6")
            self.tool_requires("flex/2.6.4")
        if self.options.with_introspection:
            self.build_requires("gobject-introspection/1.68.0")

    def layout(self):
        basic_layout(self, src_folder="src")

    def source(self):
        get(self, **self.conan_data["sources"][self.version], strip_root=True)

    def generate(self):
        tool_chain = MesonToolchain(self)

        def add_flag(name, value):
            if name in defs:
                tool_chain.project_options[name] += " " + value
            else:
                tool_chain.project_options[name] = value

        def add_compiler_flag(value):
            add_flag("c_args", value)
            add_flag("cpp_args", value)

        def add_linker_flag(value):
            add_flag("c_link_args", value)
            add_flag("cpp_link_args", value)

        if self.settings.compiler == "msvc":
            add_linker_flag("-lws2_32")
            add_compiler_flag("-%s" % self.settings.compiler.runtime)
            if int(str(self.settings.compiler.version)) < 14:
                add_compiler_flag("-Dsnprintf=_snprintf")
        if self.settings.get_safe("compiler.runtime"):
            tool_chain.project_options["b_vscrt"] = str(self.settings.compiler.runtime).lower()
        tool_chain.project_options["examples"] = "disabled"
        tool_chain.project_options["tests"] = "disabled"
        tool_chain.project_options["wrap_mode"] = "nofallback"
        tool_chain.project_options["introspection"] = "enabled" if self.options.with_introspection else "disabled"
        tool_chain.project_options["va"] = "enabled" if self.options.get_safe("with_vaapi") else "disabled"

        tool_chain.generate()
        env = VirtualBuildEnv(self)
        env.generate(scope="build")

    def build(self):
        for p in self.conan_data.get("patches", {}).get(self.version, []):
            patch(self, **p)

        meson = Meson(self)
        meson.configure()
        meson.build()

    def _fix_library_names(self, path):
        # regression in 1.16f
        if self.settings.compiler == "msvc":
            with chdir(self, path):
                for filename_old in glob.glob("*.a"):
                    filename_new = filename_old[3:-2] + ".lib"
                    self.output.info("rename %s into %s" % (filename_old, filename_new))
                    shutil.move(filename_old, filename_new)

    def package(self):
        copy(self, "COPYING", dst="licenses", src=self.source_folder)
        meson = Meson(self)
        meson.install()

        self._fix_library_names(os.path.join(self.package_folder, "lib"))
        self._fix_library_names(os.path.join(self.package_folder, "lib", "gstreamer-1.0"))
        rmdir(self, os.path.join(self.package_folder, "share"))
        rmdir(self, os.path.join(self.package_folder, "lib", "pkgconfig"))
        rmdir(self, os.path.join(self.package_folder, "lib", "gstreamer-1.0", "pkgconfig"))
        rm(self, "*.pdb", self.package_folder)

    def package_info(self):

        plugins = ["accurip",
                   "adpcmdec",
                   "adpcmenc",
                   "aiff",
                   "asfmux",
                   "audiobuffersplit",
                   "audiofxbad",
                   "audiolatency",
                   "audiomixmatrix",
                   "audiovisualizers",
                   "autoconvert",
                   "av",
                   "bayer",
                   "camerabin",
                   "codecalpha",
                   "coloreffects",
                   "debugutilsbad",
                   "dvbsubenc",
                   "dvbsuboverlay",
                   "dvdspu",
                   "faceoverlay",
                   "festival",
                   "fieldanalysis",
                   "freeverb",
                   "frei0r",
                   "gaudieffects",
                   "gdp",
                   "geometrictransform",
                   "id3tag",
                   "inter",
                   "interlace",
                   "ivfparse",
                   "ivtc",
                   "jp2kdecimator",
                   "jpegformat",
                   "rfbsrc",
                   "midi",
                   "mpegpsdemux",
                   "mpegpsmux",
                   "mpegtsdemux",
                   "mpegtsmux",
                   "mxf",
                   "netsim",
                   "rtponvif",
                   "pcapparse",
                   "pnm",
                   "proxy",
                   "legacyrawparse",
                   "removesilence",
                   "rist",
                   "rtmp2",
                   "rtpmanagerbad",
                   "sdpelem",
                   "segmentclip",
                   "siren",
                   "smooth",
                   "speed",
                   "subenc",
                   "switchbin",
                   "timecode",
                   "transcode",
                   "videofiltersbad",
                   "videoframe_audiolevel",
                   "videoparsersbad",
                   "videosignal",
                   "vmnc",
                   "y4mdec"]

        self.cpp_info.components["gstreamer-codecparsers-1.0"].names["pkg_config"] = "gstreamer-codecparsers-1.0"
        self.cpp_info.components["gstreamer-codecparsers-1.0"].requires = ["gstreamer::gstreamer", "gst-plugins-base::gst-plugins-base", "glib::glib"]
        self.cpp_info.components["gstreamer-codecparsers-1.0"].libs = ["gstcodecparsers-1.0"]
        self.cpp_info.components["gstreamer-codecparsers-1.0"].includedirs = [os.path.join("include", "gstreamer-1.0")]
        
        # vaapi plugin is not a component, but it needs vaapi.
        # this avoids "The direct dependency 'vaapi' is not used by any '(cpp_info/components).requires'." error
        if self.options.get_safe("with_vaapi"):
            self.cpp_info.components["gst-vaapi-placeholder"].requires = ["vaapi::vaapi"]

        gst_plugin_path = os.path.join(self.package_folder, "lib", "gstreamer-1.0")
        if self.options.shared:
            #self.output.info("Appending GST_PLUGIN_PATH env var : %s" % gst_plugin_path)
            #self.cpp_info.bindirs.append(gst_plugin_path)
            self.runenv_info.prepend_path("GST_PLUGIN_PATH", gst_plugin_path)
            self.env_info.GST_PLUGIN_PATH.append(gst_plugin_path)
        #else:
            #self.cpp_info.defines.append("GST_PLUGINS_BAD_STATIC")
            #self.cpp_info.libdirs.append(gst_plugin_path)
            #self.cpp_info.libs.extend(["gst%s" % plugin for plugin in plugins])

        #self.cpp_info.includedirs = ["include", os.path.join("include", "gstreamer-1.0")]
