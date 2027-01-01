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


"""Cut-flow charts of all datasets, and summed signal and background cut-flows."""

from __future__ import absolute_import
from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from madanalysis.core.main import Main
from madanalysis.enumeration.normalize_type   import NormalizeType
from madanalysis.layout.cutflow_for_dataset   import CutFlowForDataset
from madanalysis.layout.measure               import Measure
from madanalysis.layout.fom_calculation       import FomCalculation
from math                                     import sqrt
from six.moves import range

class CutFlow:
    """Cut-flows of the job.

    Attributes:
        main (``Main``): session state.
        detail (``list[CutFlowForDataset]``): cut-flow of each dataset.
        isSignal (``bool``): at least one signal dataset exists.
        isBackground (``bool``): at least one background dataset exists.
        background (``CutFlowForDataset``): summed background cut-flow.
        signal (``CutFlowForDataset``): summed signal cut-flow.
        fom (``FomCalculation``): figure-of-merit calculator.
    """

    def __init__(self,main: Main) -> None:
        """Create one cut-flow per dataset.

        Args:
            main (``Main``): session state.
        """
        self.main         = main
        self.detail       = []
        self.isSignal     = False
        self.isBackground = False
        for i in range(0,len(main.datasets)):
            self.detail.append(CutFlowForDataset(main,main.datasets[i]))
            if main.datasets[i].background:
                self.isBackground=True
            else:
                self.isSignal=True
        self.background = CutFlowForDataset(main,0)
        self.signal     = CutFlowForDataset(main,0)
        self.fom        = FomCalculation(self.main)


    def Initialize(self) -> None:
        """Compute the efficiencies of each dataset and the signal/background summaries.
        """

        # Initialize cut list for each dataset
        for item in self.detail:
            item.Initialize()
            item.Calculate()

        # Initialize B/S
        self.CalculateSummary(self.signal,background=False)
        self.CalculateSummary(self.background,background=True)


    def calculateBSratio(self,B: float,eB: float,S: float,eS: float) -> Measure:
        """Compute the figure of merit.

        Args:
            B (``float``): number of background events.
            eB (``float``): uncertainty on ``B``.
            S (``float``): number of signal events.
            eS (``float``): uncertainty on ``S``.

        Returns:
            ``Measure``:
            The figure of merit and its uncertainty.
        """
        return self.fom.Compute(S,eS,B,eB)


    def CalculateSummary(self,summary: CutFlowForDataset,background: bool = True) -> None:
        """Sum the cut-flows of the signal or background datasets.

        Event yields are summed and their uncertainties are added in quadrature.
        For signed weights, propagate the uncertainty of each sample's own
        normalisation when combining the efficiencies.

        Args:
            summary (``CutFlowForDataset``): cut-flow to fill.
            background (``bool``, default ``True``): sum the background (``True``) or signal
                (``False``) datasets.
        """

        # Ntotal
        summary.Ntotal=Measure()
        for i in range(0,len(self.detail)):
            if background!=self.main.datasets[i].background:
                continue
            summary.Ntotal.mean  += self.detail[i].Ntotal.mean
            summary.Ntotal.error += self.detail[i].Ntotal.error**2
        summary.Ntotal.error = sqrt(summary.Ntotal.error)

        # Prepare vectors
        myregs = self.main.regions.GetNames()
        if myregs == []:
            myregs = ['myregion']
        for reg in range(len(myregs)):
            if len(self.detail) > 0:
                for i in range(0, len(self.detail[0].Nselected[reg])):
                    summary.Nselected[reg].append(Measure())
                    summary.Nrejected[reg].append(Measure())
                    summary.eff[reg].append(Measure())
                    summary.effcumu[reg].append(Measure())

        # Fill selected and rejected
        for iset in range (0,len(self.detail)):
            if background!=self.main.datasets[iset].background:
                continue
            for reg in range(len(myregs)):
                for icut in range (0,len(self.detail[iset].Nselected[reg])):
                    summary.Nselected[reg][icut].mean  += self.detail[iset].Nselected[reg][icut].mean
                    summary.Nrejected[reg][icut].mean  += self.detail[iset].Nrejected[reg][icut].mean
                    summary.Nselected[reg][icut].error += self.detail[iset].Nselected[reg][icut].error**2
                    summary.Nrejected[reg][icut].error += self.detail[iset].Nrejected[reg][icut].error**2
        for reg in range(len(myregs)):
            if len(self.detail)>0:
                for icut in range(0, len(self.detail[0].Nselected[reg])):
                    summary.Nselected[reg][icut].error = sqrt(summary.Nselected[reg][icut].error)
                    summary.Nrejected[reg][icut].error = sqrt(summary.Nrejected[reg][icut].error)

        # Computing the efficiencies for samples with negative weights
        datasets = [item for item in self.detail if item.dataset.background==background]
        if any(item.Ntotal_negweight.mean<0. for item in datasets):
            for reg in range(len(myregs)):
                for icut in range(len(summary.Nselected[reg])):
                    summary.eff[reg][icut]     = self.SummaryEfficiency(summary,datasets,reg,icut,False)
                    summary.effcumu[reg][icut] = self.SummaryEfficiency(summary,datasets,reg,icut,True)
            return

        # Compute efficiencies
        for reg in range(len(myregs)):
            for i in range(0,len(summary.eff[reg])):
                if summary.Ntotal.mean!=0:
                    summary.effcumu[reg][i].mean=float(summary.Nselected[reg][i].mean)/float(summary.Ntotal.mean)
                    summary.effcumu[reg][i].error=Measure.binomialError(summary.Nselected[reg][i].mean,summary.Ntotal.mean)
                if i==0:
                    if summary.Ntotal.mean!=0:
                        summary.eff[reg][i].mean=float(summary.Nselected[reg][i].mean)/float(summary.Ntotal.mean)
                        summary.eff[reg][i].error=Measure.binomialError(summary.Nselected[reg][i].mean,summary.Ntotal.mean)
                else:
                    if summary.Nselected[reg][i-1].mean!=0:
                        summary.eff[reg][i].mean=float(summary.Nselected[reg][i].mean)/float(summary.Nselected[reg][i-1].mean)
                        summary.eff[reg][i].error=Measure.binomialError(summary.Nselected[reg][i].mean,summary.Nselected[reg][i-1].mean)


    def SummaryEfficiency(self,summary: CutFlowForDataset,datasets: list[CutFlowForDataset], reg: int,icut: int,cumulative: bool) -> Measure:
        """Compute a local or cumulative efficiency for independent datasets.

        The initial sum of weights of each sample also enters its luminosity
        normalisation. Cross sections are treated as independent inputs.
        """
        # Computing the efficiency of the combined sample
        efficiency = Measure()
        initial = cumulative or icut==0
        total = summary.Ntotal.mean if initial else summary.Nselected[reg][icut-1].mean
        if total==0.:
            efficiency.mean = efficiency.error = float('nan')
            return efficiency
        eff = summary.Nselected[reg][icut].mean / total

        # Propagating the fluctuations of each independent sample
        variance = 0.
        for item in datasets:
            ntot  = item.Ntotal_posweight.mean + item.Ntotal_negweight.mean
            ntot2 = item.Ntotal_sumw2.mean
            before2 = ntot2 if initial else item.Nselected_sumw2[reg][icut-1].mean
            after2  = item.Nselected_sumw2[reg][icut].mean

            # Accounting for the common denominator of the normalised yields
            factor = 1.
            shift  = 0.
            if self.main.normalize!=NormalizeType.NONE:
                if ntot==0.:
                    if ntot2==0. and item.Ntotal.mean==0. and item.Ntotal.error==0.: continue
                    efficiency.mean = efficiency.error = float('nan')
                    return efficiency
                before = ntot
                if not initial: before = item.Nselected_posweight[reg][icut-1].mean + item.Nselected_negweight[reg][icut-1].mean
                after = item.Nselected_posweight[reg][icut].mean + item.Nselected_negweight[reg][icut].mean
                factor = item.Ntotal.mean / ntot
                shift  = (after-eff*before) / ntot
                variance += (shift*item.Ntotal.error)**2

            # Events passing this cut, failing it, or rejected by earlier cuts
            variance += factor**2 * ((1.-eff-shift)**2 * after2 + (eff+shift)**2 * max(0.,before2-after2) + shift**2 * max(0.,ntot2-before2))

        efficiency.mean  = eff
        efficiency.error = sqrt(variance) / abs(total)
        return efficiency
