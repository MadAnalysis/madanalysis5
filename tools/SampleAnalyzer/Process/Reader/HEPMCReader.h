////////////////////////////////////////////////////////////////////////////////
//  
//  Copyright (C) 2012-2026 Jack Araz, Eric Conte & Benjamin Fuks
//  The MadAnalysis development team, email: <ma5team@iphc.cnrs.fr>
//  
//  This file is part of MadAnalysis 5.
//  Official website: <https://github.com/MadAnalysis/madanalysis5>
//  
//  MadAnalysis 5 is free software: you can redistribute it and/or modify
//  it under the terms of the GNU General Public License as published by
//  the Free Software Foundation, either version 3 of the License, or
//  (at your option) any later version.
//  
//  MadAnalysis 5 is distributed in the hope that it will be useful,
//  but WITHOUT ANY WARRANTY; without even the implied warranty of
//  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
//  GNU General Public License for more details.
//  
//  You should have received a copy of the GNU General Public License
//  along with MadAnalysis 5. If not, see <http://www.gnu.org/licenses/>
//  
////////////////////////////////////////////////////////////////////////////////


#ifndef HEPMC_READER_h
#define HEPMC_READER_h


// SampleAnalyzer headers
#include "SampleAnalyzer/Process/Reader/ReaderTextBase.h"

// STL headers
#include <cstddef>


namespace MA5
{

/// Reader for HepMC2 (IO_GenEvent) and HepMC3 (Asciiv3) ASCII files
class HEPMCReader : public ReaderTextBase
{

  // -------------------------------------------------------------
  //                        data members
  // -------------------------------------------------------------
 protected:
  /// True for a HepMC3 event listing
  MAbool hepmc3_ = false;

  /// Number of weight names given in the current HepMC3 run header
  std::size_t nWeightNames3_ = 0;

  /// Conversion factor from the HepMC2 energy unit to GeV
  MAfloat32 energy_unit_ = 1.;

  /// Length unit read from the HepMC2 sample
  MAfloat32 length_unit_ = 1.;

  /// Line saved for the next call to ReadEvent
  std::string savedline_;

  /// True until the first heavy-ion record in the file
  MAbool firstHeavyIons_ = true;

  /// Largest particle multiplicity read so far, used to reserve memory
  MAuint64 nparts_max_ = 0;

  /// Vertex information shared by the HepMC2 and HepMC3 readers
  struct HEPVertex
  {
    /// Space-time coordinates of the vertex (x, y, z, ct)
    MALorentzVector position_;

    /// True once the HepMC3 vertex position is given or inherited
    MAbool positionKnown_ = false;

    /// Indices of the incoming particles in the MC event
    std::vector<MAuint32> in_;

    /// Indices of the outgoing particles in the MC event
    std::vector<MAuint32> out_;
  };

  /// Vertices used by FinalizeEvent to build the mother and daughter lists
  std::map<MAint32,HEPVertex> vertices_;

  /// Barcode of the current production vertex in a HepMC2 event
  MAint32 currentvertex_;


  // -------------------------------------------------------------
  //                       method members
  // -------------------------------------------------------------
 public:
  /// Initialise the sample and locate the first event
  virtual MAbool ReadHeader(SampleFormat& mySample);

  /// Finalise the header (no additional processing for HepMC files)
  virtual MAbool FinalizeHeader(SampleFormat& mySample);

  /// Initialise the MC event and select the HepMC2 or HepMC3 reader
  virtual StatusCode::Type ReadEvent(EventFormat& myEvent, SampleFormat& mySample);

  /// Fill decay vertices and mother-daughter links, then compute event observables
  virtual MAbool FinalizeEvent(SampleFormat& mySample, EventFormat& myEvent);

 private:
  /// Read the run information and save the next event header (E line)
  MAbool FindEvent();

  /// Read a HepMC2 event starting from the saved E line
  StatusCode::Type ReadEvent2(EventFormat& myEvent, SampleFormat& mySample);

  /// Read a HepMC3 event starting from the saved E line
  StatusCode::Type ReadEvent3(EventFormat& myEvent, SampleFormat& mySample);


  // -------------------------------------------------------------
  //                       HepMC3 (Asciiv3)
  // -------------------------------------------------------------
  /// Check and count the weight names in the run header (W line)
  MAbool ReadWeightNames3(std::string text);

  /// Temporary HepMC3 event data used to check particle and vertex references
  struct AsciiEvent;

  // -------------------------------------------------------------
  //                     HepMC2 (IO_GenEvent)
  // -------------------------------------------------------------
  /// Decode one line and return false at the end of the event listing
  MAbool FillEvent(const std::string& line, EventFormat& myEvent, SampleFormat& mySample);

  /// Read the event scale, couplings, process id and weights (E line)
  void   FillEventInformations(const std::string& line, EventFormat& myEvent);

  /// Read the cross section and its uncertainty (C line)
  void   FillCrossSection(const std::string& line, SampleFormat& mySample);

  /// Read the units of energy and length (U line)
  void   FillUnits(const std::string& line, SampleFormat& mySample);

  /// Read the PDF information for the two incoming partons (F line)
  void   FillEventPDFInfo(const std::string& line, SampleFormat& mySample, EventFormat& myEvent);

  /// Link a new particle to its production and decay vertices (P line)
  void   FillEventParticleLine(const std::string& line, EventFormat& myEvent);

  /// Read the vertex position and save the production vertex barcode (V line)
  void   FillEventVertexLine(const std::string& line, EventFormat& myEvent);

  /// Read the list of event weight names (N line)
  MAbool FillWeightNames(const std::string& line);

  /// Skip heavy-ion information and issue a warning once per file (H line)
  MAbool FillHeavyIons(const std::string& line);

};

}

#endif
