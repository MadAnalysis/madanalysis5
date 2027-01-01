////////////////////////////////////////////////////////////////////////////////
//
//  Copyright (C) 2012-2027 Jack Araz, Eric Conte & Benjamin Fuks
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

/**
 * @file HEPMCReader.h
 * @brief Reader of HepMC2 (IO_GenEvent) and HepMC3 (Asciiv3) ASCII files.
 */

#ifndef HEPMC_READER_h
#define HEPMC_READER_h

// STL headers
#include <map>
#include <string>
#include <vector>

// SampleAnalyzer headers
#include "SampleAnalyzer/Process/Reader/ReaderTextBase.h"

namespace MA5
{

    /**
     * @brief Reader of HepMC2 and HepMC3 ASCII event files.
     *
     * The event listing identifies the format, since HepMC3 can also write HepMC2 files.
     * Both readers keep the weights in file order, with the nominal weight at index 0.
     * FinalizeEvent() builds the mother-daughter links from the vertices in both formats.
     */
    class HEPMCReader : public ReaderTextBase
    {

        // -------------------------------------------------------------
        //                        data members
        // -------------------------------------------------------------
    protected:
        /** @brief Is the current event listing in the HepMC3 Asciiv3 format? */
        MAbool hepmc3_ = false;
        /** @brief Energy unit (GeV = 1). */
        MAfloat32 energy_unit_ = 1.;
        /** @brief Length unit of the HepMC2 sample (mm = 1). */
        MAfloat32 length_unit_ = 1.;
        /** @brief First line of the next event or run. */
        std::string savedline_;
        /** @brief Is the warning about heavy-ion blocks still to be issued? */
        MAbool firstHeavyIons_ = true;
        /** @brief Maximum number of particles seen so far (for memory reservation). */
        MAuint64 nparts_max_ = 0;

        /** @brief Vertex shared by the HepMC2 and HepMC3 readers. */
        struct HEPVertex
        {
            /** @brief Space-time coordinates (x, y, z, ct). */
            MALorentzVector position_;
            /** @brief Has the HepMC3 vertex position been set or inherited? */
            MAbool positionKnown_ = false;
            /** @brief Indices of the incoming particles in the event. */
            std::vector<MAuint32> in_;
            /** @brief Indices of the outgoing particles in the event. */
            std::vector<MAuint32> out_;
        };

        /** @brief Vertices of the current event, by barcode. */
        std::map<MAint32, HEPVertex> vertices_;
        /** @brief Barcode of the current vertex (production vertex of the next particles). */
        MAint32 currentvertex_ = 0;

        // -------------------------------------------------------------
        //                       method members
        // -------------------------------------------------------------
    public:
        /**
         * @brief Identify the event listing and read the first run header.
         *
         * @param mySample sample.
         * @return false for an invalid header or if no event is found.
         */
        virtual MAbool ReadHeader(SampleFormat &mySample);

        /**
         * @brief Finalise the header (nothing to do).
         *
         * @param mySample sample.
         * @return true.
         */
        virtual MAbool FinalizeHeader(SampleFormat &mySample);

        /**
         * @brief Read the next event with the appropriate HepMC reader.
         *
         * @param myEvent event to fill.
         * @param mySample sample.
         * @return KEEP for a valid event, SKIP for a rejected event or FAILURE at the end of input.
         */
        virtual StatusCode::Type ReadEvent(EventFormat &myEvent, SampleFormat &mySample);

        /**
         * @brief Build the mother-daughter links and the decay vertices, and compute MET, MHT, TET, THT and Meff.
         *
         * @param mySample sample.
         * @param myEvent event.
         * @return true.
         */
        virtual MAbool FinalizeEvent(SampleFormat &mySample, EventFormat &myEvent);

    private:
        /**
         * @brief Read the run information and save the next E line.
         *
         * @param mySample sample to update with the run weight names.
         * @return true if an event header was found.
         */
        MAbool FindEvent(SampleFormat &mySample);

        /**
         * @brief Register weight names and their positions in file order.
         *
         * @param names weight names from a HepMC2 N line or a HepMC3 run W line.
         * @param mySample sample to update.
         */
        void SetWeightNames(const std::vector<std::string> &names, SampleFormat &mySample);

        /**
         * @brief Read a HepMC2 event starting from the saved E line.
         *
         * @param myEvent event to fill.
         * @param mySample sample.
         * @return KEEP for a valid event or SKIP for an invalid event header.
         */
        StatusCode::Type ReadEvent2(EventFormat &myEvent, SampleFormat &mySample);

        /**
         * @brief Read a HepMC3 event starting from the saved E line.
         *
         * @param myEvent event to fill after checking the particle and vertex references.
         * @param mySample sample.
         * @return KEEP for a valid event or SKIP for an inconsistent record.
         */
        StatusCode::Type ReadEvent3(EventFormat &myEvent, SampleFormat &mySample);

        // -------------------------------------------------------------
        //                       HepMC3 (Asciiv3)
        // -------------------------------------------------------------
        /**
         * @brief Decode the weight names of a HepMC3 run (W line).
         *
         * @param text run header line.
         * @param names list of names in file order.
         * @return false for an empty list or a duplicate name.
         */
        MAbool ReadWeightNames3(std::string text, std::vector<std::string> &names);

        /** @brief Temporary HepMC3 event data, held until all references have been checked. */
        struct AsciiEvent;

        // -------------------------------------------------------------
        //                     HepMC2 (IO_GenEvent)
        // -------------------------------------------------------------
        /**
         * @brief Decode a HepMC2 record following the event header and weight names.
         *
         * @param firstWord line code.
         * @param line complete record.
         * @param myEvent event.
         * @param mySample sample.
         * @return false at the end of the event listing.
         */
        MAbool FillEvent(const std::string &firstWord, const std::string &line, EventFormat &myEvent, SampleFormat &mySample);
        /**
         * @brief Decode an E line (event number, scale, couplings, process, weights).
         *
         * @param line line.
         * @param myEvent event.
         * @return false for an invalid header or an incomplete weight list.
         */
        MAbool FillEventInformations(const std::string &line, EventFormat &myEvent);
        /**
         * @brief Decode a C line (cross section and uncertainty).
         *
         * @param line line.
         * @param mySample sample.
         */
        void FillCrossSection(const std::string &line, SampleFormat &mySample);
        /**
         * @brief Decode a U line (energy and length units).
         *
         * @param line line.
         * @param mySample sample.
         */
        void FillUnits(const std::string &line, SampleFormat &mySample);
        /**
         * @brief Decode an F line (PDF information).
         *
         * @param line line.
         * @param mySample sample.
         * @param myEvent event.
         */
        void FillEventPDFInfo(const std::string &line, SampleFormat &mySample, EventFormat &myEvent);
        /**
         * @brief Decode a P line (particle).
         *
         * @param line line.
         * @param myEvent event.
         */
        void FillEventParticleLine(const std::string &line, EventFormat &myEvent);
        /**
         * @brief Decode a V line (vertex).
         *
         * @param line line.
         * @param myEvent event.
         */
        void FillEventVertexLine(const std::string &line, EventFormat &myEvent);
        /**
         * @brief Decode an N line (weight names).
         *
         * @param line line.
         * @param mySample sample.
         * @param count number of event weights.
         * @return false if the list is incomplete or inconsistent with the E line.
         */
        MAbool FillWeightNames(const std::string &line, SampleFormat &mySample, MAuint32 count);
        /**
         * @brief Decode an H line (heavy-ion information, ignored with a warning).
         *
         * @param line line.
         * @return false.
         */
        MAbool FillHeavyIons(const std::string &line);
    };

}

#endif
