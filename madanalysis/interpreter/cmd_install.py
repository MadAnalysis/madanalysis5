################################################################################
#  
#  Copyright (C) 2012-2026 Jack Araz, Eric Conte & Benjamin Fuks
#  The MadAnalysis development team, email: <ma5team@iphc.cnrs.fr>
#  
#  This file is part of MadAnalysis 5.
#  Official website: <https://github.com/MadAnalysis/madanalysis5>
#  
#  MadAnalysis 5 is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#  
#  MadAnalysis 5 is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
#  GNU General Public License for more details.
#  
#  You should have received a copy of the GNU General Public License
#  along with MadAnalysis 5. If not, see <http://www.gnu.org/licenses/>
#  
################################################################################


"""Interpreter command ``install``: download and install optional components."""

from __future__ import absolute_import
from __future__ import annotations
from copy import deepcopy
from typing import TYPE_CHECKING
from uuid import uuid4
from madanalysis.interpreter.cmd_base       import CmdBase
from madanalysis.install.install_manager    import InstallManager
from madanalysis.system.config_checker import ConfigChecker
from madanalysis.system.user_info import UserInfo
from six.moves import input
import logging, os, sys

if TYPE_CHECKING: from madanalysis.core.main import Main


class CmdInstall(CmdBase):
    """Command ``install <component>``."""

    def __init__(self,main: Main) -> None:
        """Register the ``install`` command.

        Args:
            main (``Main``): session state.
        """
        CmdBase.__init__(self,main,"install")
        self.logger = logging.getLogger('MA5')


    def do(self,args: list[str]) -> bool | str:
        """Install a component through :class:`~madanalysis.install.install_manager.InstallManager`.

        Supported components: ``samples``, ``zlib``, ``fastjet`` (with fjcontrib),
        ``HEPTopTagger``, ``gnuplot``, ``root``, ``delphes``, ``delphesMA5tune``, ``PAD``,
        ``PADForMA5tune``, ``PADForSFS`` and ``likelihood_simplifier``. ``matplotlib`` and
        ``numpy`` are deprecated (pip must be used).

        Args:
            args (``list[str]``): arguments of the command (split by
                :meth:`~madanalysis.interpreter.interpreter_base.InterpreterBase.split_arg`).

        Returns:
            ``bool | str``:
            ``'restart'`` if the session must be restarted, otherwise the success flag
            (``True`` is also returned after a syntax error).
        """

        # Checking argument number
        if len(args)!=1:
            self.logger.error("wrong number of arguments for the command 'install'.")
            self.help()
            return True

        # delphes preinstallation
        def inst_delphes(main: Main,installer: InstallManager,release: str,pad: bool = False) -> bool | str:
            """Install/activate one Delphes flavour and deactivate the other one.

            Args:
                main (``Main``): session state.
                installer (``InstallManager``): installation manager.
                release (``str``): ``'delphes'`` or ``'delphesMA5tune'``.
                pad (``bool``, default ``False``): called before a PAD installation (no warning
                    for an existing installation).

            Returns:
                ``bool | str``:
                ``'restart'`` if the session must be restarted, otherwise the success flag.
            """

            # Initialisation
            other = 'delphes' if release == 'delphesMA5tune' else 'delphesMA5tune'
            tools = os.path.join(main.archi_info.ma5dir, 'tools')
            options = UserInfo()
            options_file = os.path.join(main.archi_info.ma5dir, 'madanalysis', 'input', 'installation_options.dat')
            if not options.ReadUserOptions(options_file):
                return False
            if getattr(options, release + '_veto'):
                self.logger.error('%s is disabled in installation_options.dat.', release)
                return False

            # Deactivate() renames the library directory. Only switch MA5-managed trees.
            other_active = getattr(main.archi_info, 'has_' + other)
            if other_active:
                paths = getattr(main.archi_info, other + '_lib_paths')
                if not paths or os.path.normpath(paths[0]) != os.path.join(tools, other):
                    self.logger.error('Cannot deactivate externally managed %s.', other)
                    return False

            # Look for the requested detector, including a deactivated installation.
            # ConfigChecker records the paths it finds, so probe a copy.
            probe = ConfigChecker(deepcopy(main.archi_info), options, main.session_info, main.script, False)
            check = probe.checkDelphes if release == 'delphes' else probe.checkDelphesMA5tune

            if not check(getpaths=True):
                target = os.path.join(tools, release)
                save_on_failure = True
                try:
                    result = installer.Execute(release)
                    if result is True:
                        save_on_failure = False
                        self.logger.warning('%s installation was skipped.', release)
                        return False
                    if result != 'restart':
                        self.logger.error('%s installation failed.', release)
                        return False

                    if other_active and not installer.Deactivate(other):
                        self.logger.error('Could not deactivate %s.', other)
                        return False
                    save_on_failure = False
                finally:
                    if save_on_failure and installer.created_package_folder and os.path.isdir(target):
                        saved = target + '.saved-' + uuid4().hex
                        try:
                            os.rename(target, saved)
                        except OSError as err:
                            self.logger.error('Could not move %s aside: %s', target, err)
                        else:
                            self.logger.warning('Saved %s and its logs in %s.', release, saved)

                if pad:
                    padname = 'PAD' if release == 'delphes' else 'PADForMA5tune'
                    self.logger.info('After restarting MA5, run install %s again.', padname)
                return 'restart'

            # The requested detector already exists. Use the normal switch procedure.
            if other_active and not installer.Deactivate(other):
                return False
            status = installer.Activate(release)
            if status == -1 or not getattr(main.archi_info, 'has_' + release):
                return False
            if status == 0 and not pad:
                self.logger.info('%s is already active.', release)
            return True

        # Calling selection method
        installer=InstallManager(self.main)
        if args[0]=='samples':
            return installer.Execute('samples')
        elif args[0]=='zlib':
            return installer.Execute('zlib')
        elif args[0] in ['delphes', 'delphesMA5tune']:
            return inst_delphes(self.main,installer,args[0])
        elif args[0]=='fastjet':
            if installer.Execute('fastjet')==False:
                return False
            return installer.Execute('fastjet-contrib')
        elif args[0]=='HEPTopTagger':
            return installer.Execute('HEPTopTagger')
        elif args[0]=='gnuplot':
            return installer.Execute('gnuplot')
        elif args[0]=='matplotlib':
            self.logger.warning("This command has been deprecated.")
            self.logger.warning(f"Please use '{sys.executable} -m pip install -r requirements.txt' instead.")
            return True
        elif args[0]=='root':
            return installer.Execute('root')
        elif args[0]=='numpy':
            self.logger.warning("This command has been deprecated.")
            self.logger.warning(f"Please use '{sys.executable} -m pip install -r requirements.txt' instead.")
            return True
        elif args[0] in ['PAD', 'PADForMA5tune']:
            release = 'delphes' if args[0] == 'PAD' else 'delphesMA5tune'
            result = inst_delphes(self.main, installer, release, pad=True)
            if result is not True:
                return result
            return installer.Execute(args[0])
        elif args[0]=='PADForSFS':
            padsfs_install_check = False
            if self.main.archi_info.has_fastjet:
                padsfs_install_check = installer.Execute('PADForSFS')
            else:
                answer = "y"
                if not self.main.forced:
                    self.logger.warning("PADForSFS requires FastJet to be installed.")
                    self.logger.info("Would you like to install FastJet? [Y/N]")
                    while True:
                        answer = input("Answer : ")
                        if answer.lower() in ['y','n','yes','no', "yeap", "nope"]:
                            break
                if answer.lower() in ['y','yes',"yeap"]:
                    for package in ["fastjet", "fastjet-contrib", "PADForSFS"]:
                        if not installer.Execute(package):
                            return False
                    return 'restart'
            return padsfs_install_check
        elif args[0]=='likelihood_simplifier':
            if self.main.session_info.has_spey:
                return installer.Execute('simplify')
            else:
                # FIXME: the message mentions pyhf while the test is on Spey.
                self.logger.error("The `simplify` module requires pyhf, please retry"+ \
                                  "after installing pyhf.")
                return True
        else:
            self.logger.error("the syntax is not correct.")
            self.help()
            return True

    def help(self) -> None:
        """Display the help of the ``install`` command."""
        self.logger.info("   Syntax: install <component>")
        self.logger.info("   Download and install a MadAnalysis component from the official site.")
        # NOTE: the list below is incomplete (HEPTopTagger, root, gnuplot, likelihood_simplifier).
        self.logger.info("   List of available components: samples zlib fastjet delphes delphesMA5tune PAD PADForMA5tune PADForSFS")


    def complete(self,text: str,args: str,begidx: int,endidx: int) -> list[str]:
        """Tab completion of the ``install`` command.

        Args:
            text (``str``): word being completed.
            args (``str``): full input line.
            begidx (``int``): start index of ``text`` in the line.
            endidx (``int``): end index of ``text`` in the line.

        Returns:
            ``list[str]``:
            Names of the installable components.
        """

        # FIXME: 'args' is the input line (a string): len() counts characters, so the completion
        # is almost always empty.
        nargs = len(args)
        if not text:
            nargs +=1

        if nargs>2:
            return []
        else:
            output = ["samples","zlib","fastjet", "delphes", "delphesMA5tune",\
                "gnuplot", "matplotlib", "root" , "numpy", "PAD", "PADForMA5tune",\
                "PADForSFS", "HEPTopTagger"]
            return self.finalize_complete(text,output)



