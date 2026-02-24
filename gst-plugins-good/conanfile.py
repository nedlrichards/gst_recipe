from conan import ConanFile
from conan.errors import ConanInvalidConfiguration
from conan.tools.microsoft import msvc_runtime_flag
from conan.tools.layout import basic_layout
from conan.tools.meson import Meson, MesonToolchain
from conan.tools.env import VirtualBuildEnv, Environment
from conan.tools.layout import basic_layout
from conan.tools.files import get, copy, rm, rmdir
from conan.tools.scm import Version
import glob
import os
import shutil


class GStPluginsGoodConan(ConanFile):
    package_type = "library"
    name = "gst-plugins-good"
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
        "with_qt5": [True, False],
        "with_qt6": [True, False],
        }
    default_options = {
        "shared": False,
        "fPIC": True,
        "with_introspection": False,
        "with_qt5": False,
        "with_qt6": False
        }

    exports_sources = ["patches/*.patch"]

    generators = "PkgConfigDeps"

    @property
    def _is_msvc(self):
        return self.settings.compiler == "msvc"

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
                "gst-plugins-good %s does not support gcc older than 5" % self.version
            )
        if self.options.shared and str(msvc_runtime_flag(self)).startswith("MT"):
            raise ConanInvalidConfiguration('shared build with static runtime is not supported due to the FlsAlloc limit')

    def configure(self):
        if self.options.shared:
            del self.options.fPIC
        del self.settings.compiler.libcxx
        del self.settings.compiler.cppstd
        self.options['gstreamer'].shared = self.options.shared
        self.options['gst-plugins-base'].shared = self.options.shared

    def config_options(self):
        if self.settings.os == 'Windows':
            del self.options.fPIC

    def requirements(self):
        self.requires("glib/2.74.0@#4")
        self.requires("gstreamer/1.19.1")
        self.requires("gst-plugins-base/1.19.1")
        if (self.options.with_qt5):
            self.requires("qt/[>=5 <6]", visible=False)

    def build_requirements(self):
        self.tool_requires("meson/0.62.2")
        self.tool_requires("pkgconf/1.9.3")
        if self.settings.os == 'Windows':
            self.tool_requires("winflexbison/2.5.24")
        else:
            self.tool_requires("bison/3.7.6")
            self.tool_requires("flex/2.6.4")
        if self.options.with_introspection:
            self.tool_requires("gobject-introspection/1.68.0")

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
        if self.options.with_qt5:
            tool_chain.project_options["qt5"] = "enabled"            
            qt_pkg_config_path = os.path.join(str(self.dependencies["qt"].cpp_info.builddirs[1]))
            self.output.info(f"Copying Qt .pc files from {qt_pkg_config_path} to {self.generators_folder}")
            copy(self, "*", qt_pkg_config_path, self.generators_folder)
            
        if self.options.with_qt6:
            tool_chain.project_options["qt6"] = "enabled"

        # if self.options.local_qt_dir:
        #     qt_pkg_config_path = os.path.join(str(self.options.local_qt_dir), "lib", "pkgconfig")
        #     self.output.info(f"Copying Qt .pc files from {qt_pkg_config_path} to {self.generators_folder}")
        #     copy(self, "*", qt_pkg_config_path, self.generators_folder)

        # if self.options.local_qt_dir:
        #     qt_bin = os.path.join(str(self.options.local_qt_dir), "bin")
        #     env = Environment()
        #     env.prepend_path("PATH", qt_bin)
        #     env.vars(self).save_script("qt_env")
        
        tool_chain.generate()
        build_env = VirtualBuildEnv(self)
        build_env.generate(scope="build")

    def build(self):
        for patch in self.conan_data.get("patches", {}).get(self.version, []):
            tools.patch(**patch)

        meson = Meson(self)
        meson.configure()
        meson.build()

    def _fix_library_names(self, path):
        # regression in 1.16
        if self.settings.compiler == "msvc":
            with tools.chdir(path):
                for filename_old in glob.glob("*.a"):
                    filename_new = filename_old[3:-2] + ".lib"
                    self.output.info("rename %s into %s" % (filename_old, filename_new))
                    shutil.move(filename_old, filename_new)

    def package(self):
        copy(self, pattern="COPYING", dst="licenses", src=self.source_folder)

        meson = Meson(self)
        meson.install()

        self._fix_library_names(os.path.join(self.package_folder, "lib"))
        self._fix_library_names(os.path.join(self.package_folder, "lib", "gstreamer-1.0"))
        rmdir(self, os.path.join(self.package_folder, "share"))
        rmdir(self, os.path.join(self.package_folder, "lib", "pkgconfig"))
        rmdir(self, os.path.join(self.package_folder, "lib", "gstreamer-1.0", "pkgconfig"))
        rm(self, "*.pdb", self.package_folder)

    def package_info(self):

        plugins = ["alpha", "alphacolor",
                   "apetag",
                   "audiofx",
                   "audioparsers",
                   "auparse",
                   "autodetect",
                   "avi",
                   "cutter",
                   "debug",
                   "deinterlace",
                   "dtmf",
                   "effectv",
                   "equalizer",
                   "flv",
                   "flxdec",
                   "goom",
                   "goom2k1",
                   "icydemux",
                   "id3demux",
                   "imagefreeze",
                   "interleave",
                   "isomp4",
                   "alaw", "mulaw",
                   "level",
                   "matroska",
                   "monoscope",
                   "multifile",
                   "multipart",
                   "replaygain",
                   "rtp",
                   "rtpmanager",
                   "rtsp",
                   "shapewipe",
                   "smpte",
                   "spectrum",
                   "udp",
                   "videobox",
                   "videocrop",
                   "videofilter",
                   "videomixer",
                   "wavenc",
                   "wavparse",
                   "y4menc"]

        if self.options.with_qt5:
            plugins.append("qmlgl")

        gst_plugin_path = os.path.join(self.package_folder, "lib", "gstreamer-1.0")
        if self.options.shared:
            self.output.info("Appending GST_PLUGIN_PATH env var : %s" % gst_plugin_path)
            self.cpp_info.bindirs.append(gst_plugin_path)
            self.runenv_info.prepend_path("GST_PLUGIN_PATH", gst_plugin_path)
            self.env_info.GST_PLUGIN_PATH.append(gst_plugin_path)
        else:
            self.cpp_info.defines.append("GST_PLUGINS_GOOD_STATIC")
            self.cpp_info.libdirs.append(gst_plugin_path)
            self.cpp_info.libs.extend(["gst%s" % plugin for plugin in plugins])

        self.cpp_info.includedirs = ["include", os.path.join("include", "gstreamer-1.0")]
