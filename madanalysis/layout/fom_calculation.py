################################################################################
#  
#  Copyright (C) 2012-2027 Jack Araz, Eric Conte & Benjamin Fuks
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


"""Figure of merit (signal over background significance) and its uncertainty."""

from __future__ import absolute_import
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from madanalysis.core.main import Main
from madanalysis.layout.measure               import Measure
from math import sqrt
from math import log1p

class FomCalculation:
    """Evaluator of the figure of merit selected with ``set main.fom.formula``.

    Formulas: 1 ``S/B``, 2 ``S/sqrt(B)``, 3 ``S/(S+B)``, 4 ``S/sqrt(S+B)``,
    5 ``S/sqrt(S+B+(xB)**2)``, 6 ``sqrt(2((S+B)ln(1+S/B)-S))``.

    Attributes:
        formula (``int``): formula number (1-6).
        x (``float``): relative background uncertainty (formula 5).
    """

    def __init__(self,main: Main) -> None:
        """Read the selected formula.

        Args:
            main (``Main``): session state.
        """
        self.formula = main.fom.formula
        self.x       = main.fom.x

    def Compute(self,s: float,es: float,b: float,eb: float) -> Measure:
        """Compute the figure of merit and its propagated uncertainty.

        Args:
            s (``float``): number of signal events.
            es (``float``): uncertainty on ``s``.
            b (``float``): number of background events.
            eb (``float``): uncertainty on ``b``.

        Returns:
            ``Measure``:
            The figure of merit and its uncertainty. If the formula is undefined,
            both are set to NaN and the report displays ``N/A``.
        """

        # Initialization
        value = Measure()

        # Converting in floating value
        S=float(s)
        B=float(b)
        ES=float(es)
        EB=float(eb)

        # Mean value
        try:
            if   self.formula==1: value.mean = S/B
            elif self.formula==2: value.mean = S/sqrt(B)
            elif self.formula==3: value.mean = S/(S+B)
            elif self.formula==4: value.mean = S/sqrt(S+B)
            elif self.formula==5: value.mean = S/sqrt(S+B+(self.x*B)**2)
            elif self.formula==6:
                ratio = S/B
                logSB = log1p(ratio)
                delta = logSB-ratio
                if abs(ratio)<1.e-4:delta = ratio**2*(-1./2.+ratio*(1./3.+ratio*(-1./4.+ratio/5.)))
                value.mean = sqrt(2.*B*(ratio*logSB+delta))
        except (ZeroDivisionError,ValueError):
            value.mean = value.error = float('nan')
            return value

        # Error value
        try:
            if   self.formula==1: value.error = 1./(B**2)*sqrt(B**2*ES**2+S**2*EB**2)
            elif self.formula==2: value.error = 1./(2*pow(B,3./2.))*sqrt((2*B)**2*ES**2+S**2*EB**2)
            elif self.formula==3: value.error = 1./(S+B)**2*sqrt(B**2*ES**2+S**2*EB**2)
            elif self.formula==4: value.error = 1./(2*pow(S+B,3./2.))*sqrt((S+2*B)**2*ES**2+S**2*EB**2)
            elif self.formula==5: value.error = 1./(2*pow(S+B+(self.x*B)**2,3./2.))*sqrt((S+2*B+2*(self.x*B)**2)**2*ES**2+S**2*(2*self.x**2*B+1)**2*EB**2)
            elif self.formula==6: value.error = 1./value.mean*sqrt(ES**2*logSB**2+EB**2*delta**2)
        except (ZeroDivisionError,ValueError):
            value.error = float('nan')

        return value

