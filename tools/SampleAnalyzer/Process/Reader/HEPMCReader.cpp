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

/**
 * @file HEPMCReader.cpp
 * @brief Implementation of MA5::HEPMCReader for HepMC2 and HepMC3.
 */

// STL headers
#include <algorithm>
#include <cerrno>
#include <cctype>
#include <cmath>
#include <cstdlib>
#include <limits>
#include <set>
#include <sstream>

// SampleAnalyzer headers
#include "SampleAnalyzer/Process/Reader/HEPMCReader.h"
#include "SampleAnalyzer/Commons/Service/LogService.h"
#include "SampleAnalyzer/Commons/Service/ExceptionService.h"

using namespace MA5;

// -----------------------------------------------------------------------------
// ReadHeader
// -----------------------------------------------------------------------------
MAbool HEPMCReader::ReadHeader(SampleFormat &mySample)
{
    // Resetting the reader for the new sample
    savedline_.clear();
    vertices_.clear();
    hepmc3_ = false;
    firstHeavyIons_ = true;
    energy_unit_ = length_unit_ = 1.;
    currentvertex_ = 0;

    // Initialising the MC sample
    mySample.InitializeMC();
    mySample.SetSampleFormat(MA5FORMAT::HEPMC);
    mySample.SetSampleGenerator(MA5GEN::UNKNOWN);

    // Saving the header of the first event
    return FindEvent(mySample);
}


// -----------------------------------------------------------------------------
// FindEvent
// -----------------------------------------------------------------------------
MAbool HEPMCReader::FindEvent(SampleFormat &mySample)
{
    // Reading the saved line first, if any
    bool runHeader = false;
    std::vector<std::string> names;
    while (!savedline_.empty() || ReadLine(savedline_, false))
    {
        std::istringstream input(savedline_);
        std::string tag;
        input >> tag;

        // Keeping the E line for ReadEvent
        if (tag == "E")
        {
            // Keep the last run information when reaching the file footer
            if (runHeader)
                SetWeightNames(names, mySample);
            return true;
        }

        // Identifying the file format from the event listing
        // HepMC3 can also write events in the HepMC2 format
        if (tag == "HepMC::Asciiv3-START_EVENT_LISTING" || tag == "HepMC::IO_GenEvent-START_EVENT_LISTING")
        {
            hepmc3_ = tag == "HepMC::Asciiv3-START_EVENT_LISTING";
            names.clear();
            runHeader = true;
        }
        else if (tag.find("HepMC::") == 0 && tag.find("-START_EVENT_LISTING") != std::string::npos)
        {
            ERROR << "Unsupported HepMC listing " << tag << endmsg;
            return false;
        }
        else if (hepmc3_ && (tag == "W" || tag == "T" || tag == "A"))
        {
            // Reading the HepMC3 run information
            runHeader = true;
            if (tag == "W" && !ReadWeightNames3(savedline_, names))
            {
                ERROR << "Invalid HepMC3 run weight names" << endmsg;
                return false;
            }
        }
        savedline_.clear();
    }
    return false;
}


// -----------------------------------------------------------------------------
// FinalizeHeader
// -----------------------------------------------------------------------------
MAbool HEPMCReader::FinalizeHeader(SampleFormat &mySample)
{
    return true;
}


// -----------------------------------------------------------------------------
// ReadEvent
// -----------------------------------------------------------------------------
StatusCode::Type HEPMCReader::ReadEvent(EventFormat &myEvent, SampleFormat &mySample)
{
    // Initialising MC event
    myEvent.InitializeMC();

    // Looking for the next event after a run header or a file footer
    if ((savedline_.empty() || savedline_[0] != 'E') && !FindEvent(mySample))
        return StatusCode::FAILURE;

    // Reading the event according to the HepMC format
    return hepmc3_ ? ReadEvent3(myEvent, mySample) : ReadEvent2(myEvent, mySample);
}


// -----------------------------------------------------------------------------
// ReadEvent2
// -----------------------------------------------------------------------------
StatusCode::Type HEPMCReader::ReadEvent2(EventFormat &myEvent, SampleFormat &mySample)
{
    // Allocating memory for the particles
    myEvent.mc()->particles_.reserve(nparts_max_);

    // Reading the event header saved in FindEvent or ReadEvent2
    const bool valid = FillEventInformations(savedline_, myEvent);
    savedline_.clear();
    if (!valid)
    {
        WARNING << "Skipping HepMC2 event with an invalid header or weight list" << endmsg;
        return StatusCode::SKIP;
    }
    std::string line;

    // Loop over the HepMC2 lines
    bool named = false;
    while (ReadLine(line))
    {
        // Is this the first line of the next event?
        std::istringstream str(line);
        std::string firstWord;
        str >> firstWord;
        if (firstWord == "E")
        {
            savedline_.swap(line);
            break;
        }

        // The HepMC2 names belong to this event, unlike the HepMC3 run names
        if (firstWord == "N")
        {
            if (!FillWeightNames(line, mySample, myEvent.mc()->weights().size()))
            {
                WARNING << "Skipping HepMC2 event with invalid weight names" << endmsg;
                vertices_.clear();
                return StatusCode::SKIP;
            }
            named = true;
        }
        else if (!FillEvent(firstWord, line, myEvent, mySample)) break;
    }
    if (!named) SetWeightNames({}, mySample);

    // Normal end
    return StatusCode::KEEP;
}


// -----------------------------------------------------------------------------
// FinalizeEvent
// -----------------------------------------------------------------------------
MAbool HEPMCReader::FinalizeEvent(SampleFormat &mySample, EventFormat &myEvent)
{
    // Update the maximum number of particles per event
    if (myEvent.mc()->particles_.size() > nparts_max_)
        nparts_max_ = myEvent.mc()->particles_.size();

    // Fill the vertex information for both HepMC formats
    for (std::map<MAint32, HEPVertex>::iterator it = vertices_.begin(); it != vertices_.end(); it++)
    {
        // Decay position & lifetime
        for (MAuint32 i = 0; i < it->second.in_.size(); i++)
        {
            MCParticleFormat *part = &(myEvent.mc()->particles_[it->second.in_[i]]);
            part->decay_vertex_ = it->second.position_;
        }

        // Mother+daughter relations
        for (MAuint32 i = 0; i < it->second.in_.size(); i++)
        {
            for (MAuint32 j = 0; j < it->second.out_.size(); j++)
            {
                MCParticleFormat *mum = &(myEvent.mc()->particles_[it->second.in_[i]]);
                MCParticleFormat *dau = &(myEvent.mc()->particles_[it->second.out_[j]]);

                // Deal with HERWIG initial particle : initial part = part whose mother is itself
                if (mum != dau)
                {
                    // Safety: be sure to have not 2 same daughters
                    MAbool found = false;
                    for (MAuint32 h = 0; h < mum->daughters().size(); h++)
                    {
                        if (mum->daughters()[h] == dau)
                        {
                            found = true;
                            break;
                        }
                    }
                    if (!found)
                        mum->daughters().push_back(dau);

                    // Safety: be sure to have not 2 same mothers
                    found = false;
                    for (MAuint32 h = 0; h < dau->mothers().size(); h++)
                    {
                        if (dau->mothers()[h] == mum)
                        {
                            found = true;
                            break;
                        }
                    }
                    if (!found)
                        dau->mothers().push_back(mum);
                }
            }
        }
    }
    vertices_.clear();

    // Computing met, mht, ...
    for (MAuint32 i = 0; i < myEvent.mc()->particles_.size(); i++)
    {
        MCParticleFormat &part = myEvent.mc()->particles_[i];

        // MET, MHT, TET, THT
        if (part.statuscode() == 1 && !PHYSICS->Id->IsInvisible(part))
        {
            myEvent.mc()->MET_ -= part.momentum();
            myEvent.mc()->TET_ += part.pt();
            if (PHYSICS->Id->IsHadronic(part))
            {
                myEvent.mc()->MHT_ -= part.momentum();
                myEvent.mc()->THT_ += part.pt();
                myEvent.mc()->Meff_ += part.pt();
            }
        }
    }

    // Finalize event
    myEvent.mc()->MET_.momentum().SetPz(0.);
    myEvent.mc()->MET_.momentum().SetE(myEvent.mc()->MET_.momentum().Pt());
    myEvent.mc()->MHT_.momentum().SetPz(0.);
    myEvent.mc()->MHT_.momentum().SetE(myEvent.mc()->MHT_.momentum().Pt());
    myEvent.mc()->Meff_ += myEvent.mc()->MET_.pt();

    // Normal end
    return true;
}


// -----------------------------------------------------------------------------
// SetWeightNames
// -----------------------------------------------------------------------------
void HEPMCReader::SetWeightNames(const std::vector<std::string> &names, SampleFormat &mySample)
{
    // HepMC2 usually repeats the same N line for every event
    auto &sample = *mySample.mc();
    const auto &previous = sample.WeightNames();
    if (previous.size() == names.size())
    {
        size_t i = 0;
        for (const auto &entry : previous)
        {
            if (entry.first != static_cast<int>(i) || entry.second != names[i]) break;
            i++;
        }
        if (i == names.size()) return;
    }

    // A name is a label, even if it is numerical. The position is the weight id.
    sample.weight_names_.clear();
    sample.weight_index_.clear();
    for (size_t i = 0; i < names.size(); i++) sample.SetWeightName(i, names[i]);
}


// -----------------------------------------------------------------------------
// FillWeightNames
// -----------------------------------------------------------------------------
MAbool HEPMCReader::FillWeightNames(const std::string &line, SampleFormat &mySample, MAuint32 count)
{
    // Extracting the number of weights
    std::istringstream str(line);
    char tag;
    MAint32 nweights;
    if (!(str >> tag >> nweights) || nweights < 0 || (nweights && static_cast<MAuint32>(nweights) != count)) return false;

    // Reading the HepMC2 names, which may contain spaces inside quotes
    std::vector<std::string> names;
    for (MAint32 i = 0; i < nweights; i++)
    {
        std::string name;
        if ((str >> std::ws).peek() == '"')
        {
            str.get();
            if (!std::getline(str, name, '"') || str.eof()) return false;
        }
        else if (!(str >> name)) return false;
        names.push_back(name);
    }

    SetWeightNames(names, mySample);
    return true;
}


// -----------------------------------------------------------------------------
// FillHeavyIons
// -----------------------------------------------------------------------------
MAbool HEPMCReader::FillHeavyIons(const std::string &line)
{
    try
    {
        if (line != "")
            if (firstHeavyIons_)
                throw EXCEPTION_WARNING("HeavyIons block is not read by SampleAnalyzer", "", 0);
    }
    catch (const std::exception &e)
    {
        MANAGE_EXCEPTION(e);
    }
    firstHeavyIons_ = false;
    return false;
}

// -----------------------------------------------------------------------------
// FillEvent
// -----------------------------------------------------------------------------
MAbool HEPMCReader::FillEvent(const std::string &firstWord, const std::string &line, EventFormat &myEvent, SampleFormat &mySample)
{
    // Event units
    if (firstWord == "U") FillUnits(line, mySample);

    // Cross section
    else if (firstWord == "C") FillCrossSection(line, mySample);

    // HeavyIon line
    else if (firstWord == "H") FillHeavyIons(line);

    // PDF Info
    else if (firstWord == "F") FillEventPDFInfo(line, mySample, myEvent);

    // Vertex line
    else if (firstWord == "V") FillEventVertexLine(line, myEvent);

    // Particle Line
    else if (firstWord == "P") FillEventParticleLine(line, myEvent);

    // End
    else if (firstWord == "HepMC::IO_GenEvent-END_EVENT_LISTING") return false;

    // Other cases
    else
    {
        // ignore other cases
        try
        {
            throw EXCEPTION_WARNING("HEPMC linecode unknown", "", 0);
        }
        catch (const std::exception &e)
        {
            MANAGE_EXCEPTION(e);
        }
    }

    // Normal end
    return true;
}


// -----------------------------------------------------------------------------
// FillEventInformations
// -----------------------------------------------------------------------------
MAbool HEPMCReader::FillEventInformations(const std::string &line, EventFormat &myEvent)
{
    std::stringstream str;
    str << line;

    std::string firstc;
    MAint32 tmp = 0;

    // Filling general info
    str >> firstc;                   // character 'E'
    str >> tmp;                      // event number
    str >> tmp;                      // number of multi particle interactions
    str >> myEvent.mc()->scale_;     // event scale
    str >> myEvent.mc()->alphaQCD_;  // alpha QCD
    str >> myEvent.mc()->alphaQED_;  // alpha QED
    str >> myEvent.mc()->processId_; // signal process id
    str >> tmp;                      // barcode for signal process vertex
    str >> tmp;                      // number of vertices in this event
    str >> tmp;                      // barcode for beam particle 1
    str >> tmp;                      // barcode for beam particle 2

    // Skipping the random states
    MAint32 nrandom;
    MAint64 state;
    if (!(str >> nrandom) || nrandom < 0) return false;
    for (MAint32 i = 0; i < nrandom; i++) { if (!(str >> state)) return false; }

    // Extracting the event weights, starting with the nominal one
    MAint32 nweights;
    if (!(str >> nweights) || nweights < 0) return false;
    std::vector<MAfloat64> weights;
    weights.reserve(std::min<MAint32>(nweights, 1024));
    if (nweights == 0) weights.push_back(1.);
    for (MAint32 i = 0; i < nweights; i++)
    {
        MAfloat64 value;
        if (!(str >> value) || !std::isfinite(value)) return false;
        weights.push_back(value);
    }
    myEvent.mc()->setWeights(weights);
    return true;
}


// -----------------------------------------------------------------------------
// FillUnits
// -----------------------------------------------------------------------------
void HEPMCReader::FillUnits(const std::string &line, SampleFormat &mySample)
{
    std::stringstream str;
    str << line;
    std::string tmp;

    // character 'U'
    str >> tmp;

    // Unit of energy
    str >> tmp;
    if (tmp == "GEV") energy_unit_ = 1;
    else if (tmp == "MEV") energy_unit_ = 0.001;
    else if (tmp == "KEV") energy_unit_ = 0.000001;
    else ERROR << "Unknown unit of energy: " << tmp << endmsg;

    // Unit of length
    str >> tmp;
    if (tmp == "MM") length_unit_ = 1;
    else if (tmp == "CM") length_unit_ = 0.1;
    else ERROR << "Unknown unit of length: " << tmp << endmsg;

    // Set length and energy units
    mySample.mc()->SetLengthUnit(length_unit_);
    mySample.mc()->SetEnergyUnit(energy_unit_);
}


// -----------------------------------------------------------------------------
// FillCrossSection
// -----------------------------------------------------------------------------
void HEPMCReader::FillCrossSection(const std::string &line,
                                   SampleFormat &mySample)
{
    // Splitting the line in words
    std::stringstream str;
    str << line;

    // First character
    std::string firstc;
    str >> firstc;

    // xsection mean
    MAfloat64 xsectmp = 0;
    str >> xsectmp;

    // xsection error
    MAfloat64 xsectmp_err = 0;
    str >> xsectmp_err;

    // saving xsection mean & error
    if (mySample.mc() != 0)
    {
        mySample.mc()->setXsectionMean(xsectmp);
        mySample.mc()->setXsectionError(xsectmp_err);
    }
}

// -----------------------------------------------------------------------------
// FillEventPDFInfo
// -----------------------------------------------------------------------------
void HEPMCReader::FillEventPDFInfo(const std::string &line,
                                   SampleFormat &mySample,
                                   EventFormat &myEvent)
{
    std::stringstream str;
    str << line;
    std::string firstc;
    str >> firstc;
    str >> mySample.mc()->beamPDGID_.first;
    str >> mySample.mc()->beamPDGID_.second;
    str >> mySample.mc()->beamPDFID_.first;
    str >> mySample.mc()->beamPDFID_.second;
    str >> myEvent.mc()->x_.first;
    str >> myEvent.mc()->x_.second;
    str >> myEvent.mc()->PDFscale_;
    str >> myEvent.mc()->xpdf_.first;
    str >> myEvent.mc()->xpdf_.second;
}

// -----------------------------------------------------------------------------
// FillEventParticleLine
// -----------------------------------------------------------------------------
void HEPMCReader::FillEventParticleLine(const std::string &line,
                                        EventFormat &myEvent)
{
    std::stringstream str;
    str << line;

    MAfloat64 tmp; // temporary variable to fill in LorentzVector

    // Get a new particle
    MCParticleFormat *part = myEvent.mc()->GetNewParticle();
    MAchar linecode;
    MAfloat64 px = 0.;
    MAfloat64 py = 0.;
    MAfloat64 pz = 0.;
    MAfloat64 e = 0.;
    MAuint32 partnum;
    MAint32 decay_barcode;

    str >> linecode;          // letter 'P'
    str >> partnum;           // particle number
    str >> part->pdgid_;      // pdgid
    str >> px;                // Lorentz-vector px
    str >> py;                // Lorentz-vector py
    str >> pz;                // Lorentz-vector pz
    str >> e;                 // Lorentz-vector e
    str >> tmp;               // Lorentz-vector mass
    str >> part->statuscode_; // statuscode
    str >> tmp;               // polarisation theta
    str >> tmp;               // polarisation phi
    str >> decay_barcode;     // pointer to the decay vertex

    part->momentum_.SetPxPyPzE(px * energy_unit_, py * energy_unit_, pz * energy_unit_, e * energy_unit_);
    MAuint32 part_index = myEvent.mc()->particles_.size() - 1;

    // Register the particle at its production and decay vertices
    vertices_[currentvertex_].out_.push_back(part_index);
    vertices_[decay_barcode].in_.push_back(part_index);
}


// -----------------------------------------------------------------------------
// FillEventVertexLine
// -----------------------------------------------------------------------------
void HEPMCReader::FillEventVertexLine(const std::string &line, EventFormat &myEvent)
{
    std::stringstream str;
    str << line;

    // Reading the vertex barcode, id and space-time coordinates
    MAchar linecode;
    MAint32 barcode;
    MAfloat64 id, x, y, z, t;
    if (!(str >> linecode >> barcode >> id >> x >> y >> z >> t)) return;

    // Updating the position only, as an earlier particle line may have
    // already added an incoming particle to this vertex.
    vertices_[barcode].position_.SetXYZT(x, y, z, t);

    // Saving the production vertex for the following particle lines
    currentvertex_ = barcode;
}


// -----------------------------------------------------------------------------
// Native HepMC3 ASCII (Asciiv3). See S. Jeon's proposal in MA5 PR #324.
// -----------------------------------------------------------------------------

// -----------------------------------------------------------------------------
// ReadInt
// -----------------------------------------------------------------------------
/**
 * @brief Read one signed 32-bit integer, including the field separator check.
 *
 * @param p current field, advanced on success.
 * @param value parsed integer.
 * @return false for a missing, invalid or out-of-range field.
 */
static bool ReadInt(const char *&p, MAint32 &value)
{
    char *end;
    errno = 0;

    // Checking the range of the integer and the field separator
    const long n = std::strtol(p, &end, 10);
    if (p == end || errno == ERANGE || n < std::numeric_limits<MAint32>::min() || n > std::numeric_limits<MAint32>::max() || (*end && !std::isspace(static_cast<unsigned char>(*end))))
        return false;

    // Moving to the next field only after a successful conversion
    value = static_cast<MAint32>(n);
    p = end;
    return true;
}


// -----------------------------------------------------------------------------
// ReadReal
// -----------------------------------------------------------------------------
/**
 * @brief Read one finite floating-point field.
 *
 * @param p current field, advanced on success.
 * @param value parsed number.
 * @return false for an invalid field.
 */
static bool ReadReal(const char *&p, MAfloat64 &value)
{
    char *end;

    // Checking the value and the separator between two fields
    value = std::strtod(p, &end);
    if (p == end || !std::isfinite(value) || (*end && !std::isspace(static_cast<unsigned char>(*end)))) return false;
    p = end;
    return true;
}


// -----------------------------------------------------------------------------
// ReadPosition
// -----------------------------------------------------------------------------
/**
 * @brief Read the optional space-time coordinates of an event or vertex.
 *
 * @param in stream following the compulsory fields.
 * @param position coordinates in the input length unit.
 * @return true if the position is absent or all four coordinates are present.
 */
static bool ReadPosition(std::istream &in, MALorentzVector &position)
{
    // The position is optional for both the event and the vertex.
    if (!in) return false;
    if ((in >> std::ws).eof()) return true;

    // Reading the four coordinates following the @ sign
    char at;
    MAfloat64 x, y, z, t;
    if (!(in >> at >> x >> y >> z >> t) || at != '@') return false;
    position.SetXYZT(x, y, z, t);
    return (in >> std::ws).eof();
}


// -----------------------------------------------------------------------------
// ReadWeightNames3
// -----------------------------------------------------------------------------
MAbool HEPMCReader::ReadWeightNames3(std::string text, std::vector<std::string> &names)
{
    // Splitting the list of weight names in the run header
    // HepMC3 uses the two characters \| to separate consecutive names.
    for (size_t i = 0; (i = text.find("\\|", i)) != std::string::npos; i+=2) text[i] = text[i + 1] = ' ';
    std::istringstream input(text);
    std::string name;
    input >> name; // character 'W'

    // Checking for duplicates without changing the order of the names
    std::set<std::string> seen;
    names.clear();
    while (input >> name)
    {
        if (!seen.insert(name).second) return false;
        names.push_back(name);
    }
    return !names.empty();
}


// -----------------------------------------------------------------------------
// AsciiEvent
// -----------------------------------------------------------------------------
/**
 * @brief Buffer one HepMC3 event until the full particle and vertex record is available.
 *
 * A particle may refer to a parent listed later in the file. BuildGraph() resolves
 * those references before Store() updates the event and the sample.
 */
struct HEPMCReader::AsciiEvent
{
    /** @brief One P record in the original momentum units. */
    struct Particle
    {
        MAint32 id, parent, pdg, status; // particle and production ids, PDG id and status
        MAfloat64 px, py, pz, e;         // four-momentum in the input units
    };

    // Event header and lists of particles, vertices and weights
    MAint32 number = 0, np = 0, nv = 0;
    MALorentzVector origin;
    std::vector<Particle> particles;
    std::map<MAint32, HEPVertex> vertices;
    std::vector<MAfloat64> weights;

    // Conversion factors to GeV and mm
    MAfloat64 energy = 1., length = 1.;

    // Event attributes
    MAfloat64 scale = 0., alphaQCD = 0., alphaQED = 0., pdfScale = 0.;
    MAuint32 process = 0;                    // signal process id
    MAint32 cycles = 0;                      // presence of cycles in the event
    std::pair<MAfloat64, MAfloat64> x, xpdf; // momentum fractions and x*f(x,Q)
    std::pair<MAuint32, MAuint32> pdfIDs;    // PDF set ids
    MAfloat64 xsec = 0., xerr = 0.;          // cross section and associated error
    bool hasXsec = false;

    // -------------------------------------------------------------------------
    // Header
    // -------------------------------------------------------------------------
    /**
     * @brief Read the event number, vertex and particle counts, and optional origin.
     *
     * @param line HepMC3 E line.
     * @return true for a valid event header.
     */
    bool Header(const std::string &line)
    {
        // Reading the event number and the numbers of vertices and particles
        std::istringstream in(line);
        std::string tag;
        if (!(in >> tag >> number >> nv >> np) || tag != "E" || np < 0 || nv < 0 || !ReadPosition(in, origin)) return false;

        // Limiting the initial allocation until the particle count is checked
        particles.reserve(std::min<MAint32>(np, 16384));
        return true;
    }

    // -------------------------------------------------------------------------
    // ReadParticle
    // -------------------------------------------------------------------------
    /**
     * @brief Save a particle and its production reference for BuildGraph().
     *
     * @param p first field after the P tag.
     * @return false if the particle fields or identifiers are invalid.
     */
    bool ReadParticle(const char *p)
    {
        // Extracting the particle information from the P line
        // The generated mass is read here. MA5 computes m() from the four-momentum
        Particle a;
        MAfloat64 mass;
        if (particles.size() >= static_cast<size_t>(np) || !ReadInt(p, a.id) || !ReadInt(p, a.parent) ||
            !ReadInt(p, a.pdg) || !ReadReal(p, a.px) || !ReadReal(p, a.py) || !ReadReal(p, a.pz) ||
            !ReadReal(p, a.e) || !ReadReal(p, mass) || !ReadInt(p, a.status) ||
            a.status < std::numeric_limits<MAint16>::min() || a.status > std::numeric_limits<MAint16>::max() ||
            a.id < 1 || a.id > np || a.parent < -nv || a.parent > np || a.parent == a.id)
            return false;

        // Saving the particle until all production vertices are known
        particles.push_back(a);
        return true;
    }

    // -------------------------------------------------------------------------
    // ReadVertex
    // -------------------------------------------------------------------------
    /**
     * @brief Read an explicit vertex and its incoming particles.
     *
     * @param in stream following the V tag.
     * @return false for an invalid vertex or a duplicate vertex identifier.
     */
    bool ReadVertex(std::istream &in)
    {
        // Reading the vertex id and status
        MAint32 id, status, parent;
        char delimiter;
        if (!(in >> id >> status >> delimiter) || id >= 0 || id < -nv || delimiter != '[' || vertices.count(id)) return false;

        // Extracting the list of incoming particle ids between brackets
        // Particle ids start at 1 in the file and indices start at 0 in MA5.
        auto &vertex = vertices[id];
        if ((in >> std::ws).peek() == ']') in.get();
        else
        {
            do
            {
                if (!(in >> parent >> delimiter) || parent < 1 || parent > np) return false;
                vertex.in_.push_back(parent - 1);
            } while (delimiter == ',');
            if (delimiter != ']') return false;
        }

        // Reading the vertex position, if supplied
        return ReadPosition(in, vertex.position_);
    }

    // -------------------------------------------------------------------------
    // ReadAttribute
    // -------------------------------------------------------------------------
    /**
     * @brief Read an event attribute, ignoring unknown generator-specific names.
     *
     * @param in attribute name and value.
     * @return false for an incomplete or invalid recognised attribute.
     */
    bool ReadAttribute(std::istream &in)
    {
        // Getting the name of the event attribute
        std::string name;
        if (!(in >> name)) return false;

        // Event scale, couplings, process id and presence of cycles
        if (name == "event_scale")            in >> scale;
        else if (name == "alphaQCD")          in >> alphaQCD;
        else if (name == "alphaQED")          in >> alphaQED;
        else if (name == "signal_process_id") in >> process;
        else if (name == "cycles")            in >> cycles;
        else if (name == "GenCrossSection")
        {
            // Reading the nominal cross section and its uncertainty
            in >> xsec >> xerr;
            hasXsec = true;
        }
        else if (name == "GenPdfInfo")
        {
            // PDF information for the two incoming partons
            // The beam PDG ids are obtained from the particles with status 4.
            MAint32 parton1, parton2;
            in >> parton1 >> parton2 >> x.first >> x.second >> pdfScale >> xpdf.first >> xpdf.second >> pdfIDs.first >> pdfIDs.second;
        }
        return !in.fail();
    }

    // -------------------------------------------------------------------------
    // Record
    // -------------------------------------------------------------------------
    /**
     * @brief Decode one record from a HepMC3 event.
     *
     * @param line record including the line code.
     * @return false for a malformed record.
     */
    bool Record(const std::string &line)
    {
        if (line.size() < 2 || !std::isspace(static_cast<unsigned char>(line[1]))) return false;

        // Skipping the line code and reading particle lines directly
        const char *p = line.c_str() + 1;
        if (line[0] == 'P') return ReadParticle(p);

        // Getting the object to which the attribute is attached
        // An id equal to 0 corresponds to the event.
        if (line[0] == 'A')
        {
            MAint32 id;
            if (!ReadInt(p, id)) return false;
            if (id != 0) return true; // ignore particle and vertex attributes
        }
        std::istringstream in(p);
        switch (line[0])
        {
            case 'V': return ReadVertex(in);
            case 'A': return ReadAttribute(in);
            case 'U':
            {
                // Units of energy and length for the current event
                std::string momentum, distance;
                if (!(in >> momentum >> distance) || (momentum != "GEV" && momentum != "MEV") || (distance != "MM" && distance != "CM")) return false;
                energy = momentum == "MEV" ? 0.001 : 1.;
                length = distance == "CM" ? 10. : 1.;
                return true;
            }
            case 'W':
            {
                // Extracting the event weights in the order of the run header
                MAfloat64 value;
                while (in >> std::ws && !in.eof())
                {
                    if (!(in >> value) || !std::isfinite(value)) return false;
                    weights.push_back(value);
                }
                return !weights.empty();
            }
            default: return true; // other generator-specific records
        }
    }

    // -------------------------------------------------------------------------
    // BuildGraph
    // -------------------------------------------------------------------------
    /**
     * @brief Resolve particle references, implicit vertices and inherited positions.
     *
     * @return false if the declared counts or links are inconsistent.
     */
    bool BuildGraph()
    {
        // Checking the number of particles given in the E line
        if (particles.size() != static_cast<size_t>(np)) return false;

        // Finding the production vertex of each particle from its id
        // The P lines may be given in any order.
        std::vector<HEPVertex *> production(np, nullptr);
        std::vector<bool> seen(np, false);
        for (const Particle &a : particles)
        {
            const size_t i = a.id - 1;
            if (seen[i]) return false;
            seen[i] = true;

            // No production vertex
            if (!a.parent) continue;

            // Negative reference = vertex id given on a V line
            // Positive reference = id of the only incoming particle
            // In the latter case all daughters share the same implicit vertex
            if (a.parent < 0 && !vertices.count(a.parent)) return false;
            auto &v = vertices[a.parent];
            if (a.parent > 0 && v.in_.empty()) v.in_.push_back(a.parent - 1);
            v.out_.push_back(i);
            production[i] = &v;
        }

        // Counting both explicit and implicit vertices
        if (vertices.size() != static_cast<size_t>(nv)) return false;

        // Checking that each particle has at most one decay vertex
        // and that it differs from its production vertex
        std::fill(seen.begin(), seen.end(), false);
        for (auto &entry : vertices)
        {
            auto &v = entry.second;
            for (auto index : v.in_)
            {
                if (seen[index] || production[index] == &v) return false;
                seen[index] = true;
            }

            // Converting x, y, z and ct to mm
            // Four zero coordinates correspond to an unspecified position.
            auto &pos = v.position_;
            pos = pos * length;
            v.positionKnown_ = pos.X() != 0. || pos.Y() != 0. || pos.Z() != 0. || pos.T() != 0.;
        }

        // For a vertex with no position, going back to the production
        // vertex of its first incoming particle. If no position is found,
        // using the event origin
        origin = origin * length;
        std::vector<HEPVertex *> path;
        for (auto &entry : vertices)
        {
            HEPVertex *v = &entry.second;
            path.clear();
            while (v && !v->positionKnown_)
            {
                path.push_back(v);

                // Marking each visited vertex to avoid infinite loops
                // For events flagged with cycles, using the origin directly
                v->positionKnown_ = true;
                v->position_ = origin;
                v = cycles || v->in_.empty() ? nullptr : production[v->in_.front()];
            }

            // Assigning the same position to all intermediate vertices
            for (auto *child : path) child->position_ = v ? v->position_ : origin;
        }
        return true;
    }

    // -------------------------------------------------------------------------
    // Store
    // -------------------------------------------------------------------------
    /**
     * @brief Transfer a validated event and its weights to SampleAnalyzer.
     *
     * @param event particles, weights and event metadata to fill.
     * @param sample beam, unit and cross-section information to update.
     */
    void Store(MCEventFormat &event, MCSampleFormat &sample)
    {
        // Filling the particle collection in the order of the particle ids
        // The vertex lists refer to these same indices
        event.particles_.resize(np);
        MAint32 beams[2] = {};
        size_t nBeams = 0;
        for (const Particle &a : particles)
        {
            auto &part = event.particles_[a.id - 1];
            part.pdgid_ = a.pdg;
            part.statuscode_ = a.status;
            part.momentum_.SetPxPyPzE(a.px * energy, a.py * energy, a.pz * energy, a.e * energy);

            // Identifying the beam particles
            if (a.status == 4)
            {
                if (nBeams < 2) beams[nBeams] = a.id - 1;
                nBeams++;
            }
        }

        // Filling the beam information only for an unambiguous pair
        if (nBeams == 2)
        {
            // Ordering the beams according to their particle ids
            if (beams[1] < beams[0]) std::swap(beams[0], beams[1]);
            const auto &first = event.particles_[beams[0]];
            const auto &second = event.particles_[beams[1]];
            sample.setBeamPDGID(first.pdgid(), second.pdgid());
            sample.setBeamE(first.e(), second.e());
        }
        else
        {
            // Clearing any beam information from the previous event
            sample.setBeamPDGID(0, 0);
            sample.setBeamE(0., 0.);
        }

        // Filling the sample information
        sample.SetEnergyUnit(energy);
        sample.SetLengthUnit(1.); // stored positions are already in mm
        if (hasXsec)
        {
            sample.setXsectionMean(xsec);
            sample.setXsectionError(xerr);
        }
        sample.beamPDFID_ = pdfIDs;

        // PDF information, event scale and couplings
        event.x_ = x;
        event.xpdf_ = xpdf;
        event.PDFscale_ = pdfScale;
        event.scale_ = scale;
        event.alphaQCD_ = alphaQCD;
        event.alphaQED_ = alphaQED;
        event.processId_ = process;

        // The first entry is the nominal event weight, including when it is zero
        if (weights.empty()) weights.push_back(1.);
        event.setWeights(weights);
    }
};


// -----------------------------------------------------------------------------
// ReadEvent3
// -----------------------------------------------------------------------------
StatusCode::Type HEPMCReader::ReadEvent3(EventFormat &myEvent, SampleFormat &mySample)
{
    // Reading the event header saved in FindEvent or ReadEvent3
    AsciiEvent data;
    std::string error;
    if (!data.Header(savedline_)) error = "invalid event header";
    savedline_.clear();

    // Loop over the HepMC3 lines
    std::string line;
    while (ReadLine(line, false))
    {
        const auto start = line.find_first_not_of(" \t\r\n\v\f");
        if (start != 0) line.erase(0, start);
        if (line.empty() || line[0] == '#') continue;

        // Looking for the next event or run
        // After a P or V line, W and A refer to the next run.
        // For instance, W 0 then defines a weight named 0 and must
        // leave the weight of the current event unchanged
        const bool graph = !data.particles.empty() || !data.vertices.empty();
        const char tag = line[0];
        if (tag == 'E' || tag == 'T' || line.compare(0, 7, "HepMC::") == 0 || (tag == 'W' && (graph || !data.weights.empty())) || (tag == 'A' && graph))
        {
            // Saving the line for the next call to ReadEvent
            savedline_.swap(line);
            break;
        }

        // Keeping the first error and reading up to the next event or run
        if (error.empty() && !data.Record(line)) error = std::string("invalid ") + tag + " record";
    }

    // Checking the weights and reconstructing the production and decay vertices
    const auto &names = mySample.mc()->WeightNames();
    if (error.empty() && !names.empty() && data.weights.size() != names.size()) error = "weight count differs from run header";
    if (error.empty() && !data.BuildGraph()) error = "inconsistent particle or vertex counts, IDs or links";

    // Skipping incomplete or inconsistent events
    if (!error.empty())
    {
        WARNING << "Skipping HepMC3 event " << data.number << " (" << error << ")" << endmsg;
        return StatusCode::SKIP;
    }

    // Filling the MC event and transferring the vertices to FinalizeEvent
    data.Store(*myEvent.mc(), *mySample.mc());
    vertices_.swap(data.vertices);
    return StatusCode::KEEP;
}
