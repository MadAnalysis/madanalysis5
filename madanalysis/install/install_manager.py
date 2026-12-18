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


"""Dispatcher of the ``install`` command."""

from __future__ import absolute_import
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from madanalysis.core.main import Main
import logging

from string_tools import StringTools
from chronometer  import Chronometer

class InstallManager():
    """Select the installer of a package and run the installation steps."""

    def __init__(self,main: Main) -> None:
        """Create the manager.

        Args:
            main (``Main``): session state.
        """
        self.main   = main
        self.logger = logging.getLogger('MA5')
        self.chrono = Chronometer()
        self.created_package_folder = False

    def Execute(self, rawpackage: str) -> bool | str:
        """Install a package.

        The installer class of the package is selected and its methods are called (when
        defined) in the following order: ``Detect`` (and ``Remove`` of a previous
        installation), ``GetNcores``, ``CreatePackageFolder``, ``CreateTmpFolder``,
        ``Download`` (only with web access), ``Unpack``, ``Configure``, ``Build``,
        ``PreCheck``, ``Clean``, ``Install`` and ``Check``.

        Args:
            rawpackage (``str``): name of the package (case-insensitive): ``zlib``,
                ``fastjet``, ``fastjet-contrib``, ``heptoptagger``, ``delphes``,
                ``delphesma5tune``, ``samples``, ``gnuplot``, ``matplotlib``, ``root``,
                ``numpy``, ``pad``, ``padforma5tune``, ``padforsfs`` or ``simplify``.

        Returns:
            ``bool | str``:
            ``'restart'`` if MadAnalysis 5 must be restarted, ``True`` on success (or when the
            installation is skipped), ``False`` on failure.
        """

        # Selection of the package
        self.created_package_folder = False
        package=rawpackage.lower()
        if package=='zlib':
            from madanalysis.install.install_zlib import InstallZlib
            installer=InstallZlib(self.main)
        elif package=='fastjet':
            from madanalysis.install.install_fastjet import InstallFastjet
            installer=InstallFastjet(self.main)
        elif package=='fastjet-contrib':
            from madanalysis.install.install_fastjetcontrib import InstallFastjetContrib
            installer=InstallFastjetContrib(self.main)
        elif package=='heptoptagger':
            if self.main.archi_info.has_fastjet and self.main.archi_info.has_fjcontrib:
                from madanalysis.install.install_heptoptagger import InstallHEPTopTagger
                installer=InstallHEPTopTagger(self.main)
            else:
                self.logger.error("HEPTopTagger requires FastJet and the FJContrib libraries to be installed. Installation skipped")
                return True
        elif package in ['delphes', 'delphesma5tune']:
            if self.main.archi_info.has_root:
                from madanalysis.install.install_delphes import InstallDelphes
                installer=InstallDelphes(self.main,package)
            else:
                self.logger.warning('the package "'+rawpackage+'" cannot be installed without root; installation skipped')
                return True
        elif package=='samples':
            from madanalysis.install.install_samples import InstallSamples
            installer=InstallSamples(self.main)
        elif package=='gnuplot':
            from madanalysis.install.install_gnuplot import InstallGnuplot
            installer=InstallGnuplot(self.main)
        elif package=='matplotlib':
            from madanalysis.install.install_matplotlib import InstallMatplotlib
            installer=InstallMatplotlib(self.main)
        elif package=='root':
            from madanalysis.install.install_root import InstallRoot
            installer=InstallRoot(self.main)
        elif package=='numpy':
            from madanalysis.install.install_numpy import InstallNumpy
            installer=InstallNumpy(self.main)
        elif package in ['pad', 'padforma5tune', 'padforsfs']:
            if package == 'padforsfs' or self.main.archi_info.has_root:
                from madanalysis.install.install_pad import InstallPad
                installer=InstallPad(self.main, rawpackage)
            else:
                self.logger.warning('The package "' + rawpackage + '" requires ROOT. Installation skipped.')
                return True
        elif package=='simplify':
            from madanalysis.install.install_simplify import InstallSimplify
            installer=InstallSimplify(self.main)
        else:
            self.logger.error('the package "'+rawpackage+'" is unknown')
            return False

        # Writing the Makefiles
        self.logger.info("")
        self.logger.info("   **********************************************************")
        self.logger.info("   "+StringTools.Center('Installing '+rawpackage,57))
        self.logger.info("   **********************************************************")

        # Chrono start
        self.chrono.Start()

        # 0. Detecting previous installation
        if hasattr(installer, 'Detect'):
            self.logger.info("   Detecting a previous installation ...")
            if installer.Detect():
                self.logger.info("   => found")
                self.logger.info("   Removing the previous installation ...")
                ok1, ok2 = installer.Remove(question=True)
                if not ok1 and not ok2:
                    self.PrintBad()
                    return False
                elif not ok1 and ok2:
                    self.PrintSkip()
                    return True
            else:
                self.logger.info("   => not found. OK")

        # 1. Asking for number of cores
        if hasattr(installer, 'GetNcores'):
            installer.GetNcores()
            self.logger.info("   **********************************************************")

        # 2. Creating a folder
        if hasattr(installer, 'CreatePackageFolder'):
            self.logger.info("   Creating a devoted folder ...")
            if not installer.CreatePackageFolder():
                self.PrintBad()
                return False
            self.created_package_folder = True

        # 3. Creating a temporary folder
        if hasattr(installer, 'CreateTmpFolder'):
            self.logger.info("   Creating a temporary folder ...")
            if not installer.CreateTmpFolder():
                self.PrintBad()
                return False

        # 4. Downloading
        if hasattr(installer, 'Download'):
            if self.main.session_info.has_web:
                self.logger.info("   Downloading the package ...")
                if not installer.Download():
                    self.PrintBad()
                    return False
            # NOTE: without web access the installation continues and usually fails at the Unpack step.
            else:
                self.logger.warning("   Download is not allowed because the internet access is disabled.")

        # 5. Unpacking
        if hasattr(installer, 'Unpack'):
            self.logger.info("   Unpacking the package ...")
            if not installer.Unpack():
                self.PrintBad()
                return False

        # 6. Configuring
        if hasattr(installer, 'Configure'):
            self.logger.info("   Configuring the package ...")
            if not installer.Configure():
                self.PrintBad()
                return False

        # 7. Compiling
        if hasattr(installer, 'Build'):
            self.logger.info("   Building the package ...")
            if not installer.Build():
                self.PrintBad()
                return False

        # 8. Checking
        if hasattr(installer, 'PreCheck'):
            self.logger.info("   Checking the building ...")
            if not installer.PreCheck():
                self.PrintBad()
                return False

        # 9. Clean
        if hasattr(installer, 'Clean'):
            self.logger.info("   Cleaning the building ...")
            if not installer.Clean():
                self.PrintBad()
                return False

        # 9. Install
        if hasattr(installer, 'Install'):
            self.logger.info("   Transfering the data from the temporary to the definitive folder ...")
            if not installer.Install():
                self.PrintBad()
                return False

        # 10. Checking (again)
        if hasattr(installer, 'Check'):
            self.logger.info("   Checking the installation ...")
            if not installer.Check():
                self.PrintBad()
                return False

        # 11. End: restart MA5 session?
        self.PrintGood()

        if installer.NeedToRestart():
            return 'restart'
        else:
            return True

    def PrintGood(self) -> None:
        """Log the successful end of an installation and its duration."""
        self.logger.info("   Installation complete.")

        # Chrono end
        self.chrono.Stop()
        self.logger.info("   Elapsed time = "+self.chrono.Display())

        self.logger.info('   => Status: \x1b[32m'+'[OK]'+'\x1b[0m')
        self.logger.info("   **********************************************************")
        self.logger.info("")

    def PrintSkip(self) -> None:
        """Log that the installation has been skipped."""
        self.logger.info("   Installation skipped.")

        # Chrono end
        self.chrono.Stop()
        self.logger.info("   Elapsed time = "+self.chrono.Display())

        self.logger.info('   => Status: \x1b[35m'+'[SKIPPED]'+'\x1b[0m')
        self.logger.info("   **********************************************************")
        self.logger.info("")

    def PrintBad(self) -> None:
        """Log the failure of an installation."""
        self.logger.info("   Installation NOT complete.")

        # Chrono end
        self.chrono.Stop()
        self.logger.info("   Elapsed time = "+self.chrono.Display())

        self.logger.info('   => Status: \x1b[31m'+'[FAILURE]'+'\x1b[0m')
        self.logger.info("   **********************************************************")
        self.logger.info("")

    def Deactivate(self, rawpackage: str) -> bool:
        """Deactivate Delphes or Delphes-MA5tune.

        Args:
            rawpackage (``str``): ``delphes`` or ``delphesma5tune``.

        Returns:
            ``bool``:
            ``True`` on success.
        """
        package=rawpackage.lower()
        if package in ['delphes', 'delphesma5tune']:
            from madanalysis.install.install_delphes import InstallDelphes
            installer=InstallDelphes(self.main,package)
            if not installer.Deactivate():
                return False
        else:
            self.logger.error('the package "'+rawpackage+'" is unknown')
            return False

        return True


    def Activate(self, rawpackage: str) -> int:
        """Reactivate Delphes or Delphes-MA5tune.

        Args:
            rawpackage (``str``): ``delphes`` or ``delphesma5tune``.

        Returns:
            ``int``:
            Result of :meth:`~madanalysis.install.install_delphes.InstallDelphes.Activate`
            (``-1`` on error or for an unknown package).
        """
        package=rawpackage.lower()
        if package in ['delphes', 'delphesma5tune']:
            from madanalysis.install.install_delphes import InstallDelphes
            installer=InstallDelphes(self.main, package)
            return installer.Activate()
        else:
            self.logger.error('the package "'+rawpackage+'" is unknown')
            # NOTE: an int is returned here whereas Deactivate returns a bool.
            return -1

