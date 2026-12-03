// span-portfolio-margin-engine — C++17 core
//
// Computes SPAN-style scanning risk for a portfolio of listed futures and
// options, one commodity group at a time, over a 16-scenario price/vol grid.
//
// Input  : TSV positions file. One position per line:
//          group  symbol  kind  qty  under_price  strike  expiry_yrs  vol  rate  multiplier  scan_range  vol_shift
//          kind is FUT, CALL or PUT. qty is signed (long positive).
// Output : margins TSV, one line per group:
//          group  scanning_risk  worst_scenario  short_option_minimum
//          plus a scenario-detail TSV (group, scenario, pnl).
//
// The scenario grid is a simplified SPAN-style grid (price moves as a
// fraction of the scanning range, vol moves by +/- one vol shift), documented
// in the README. This is a teaching model inspired by SPAN, not CME's
// proprietary SPAN implementation, and all prices are synthetic.

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace {

struct Position {
    std::string group;
    std::string symbol;
    std::string kind;  // FUT, CALL, PUT
    double qty = 0;
    double under = 0;
    double strike = 0;
    double expiry = 0;  // years
    double vol = 0;     // decimal, e.g. 0.25
    double rate = 0;    // risk-free rate, decimal
    double mult = 1;
    double scan = 0;       // scanning range, price units
    double vol_shift = 0;  // absolute vol shift, decimal
};

// (price fraction of scanning range, vol direction) for the 16 scenarios.
const double kPriceFrac[16] = {0,    0,    0,    1.0 / 3, 1.0 / 3, -1.0 / 3, -1.0 / 3,
                               2.0 / 3, 2.0 / 3, -2.0 / 3, -2.0 / 3, 1, 1, -1, -1, 1};
const double kVolDir[16] = {0, 1, -1, 1, -1, 1, -1, 1, -1, 1, -1, 1, -1, 1, -1, 0};

double norm_cdf(double x) { return 0.5 * std::erfc(-x / std::sqrt(2.0)); }

double bs_price(const Position& p, double s, double sigma) {
    if (p.kind == "FUT") return s;
    const double k = p.strike;
    const double t = p.expiry;
    const double r = p.rate;
    if (t <= 0 || sigma <= 0) {
        const double intrinsic =
            (p.kind == "CALL") ? std::max(s - k, 0.0) : std::max(k - s, 0.0);
        return intrinsic;
    }
    const double d1 = (std::log(s / k) + (r + 0.5 * sigma * sigma) * t) /
                      (sigma * std::sqrt(t));
    const double d2 = d1 - sigma * std::sqrt(t);
    const double disc = std::exp(-r * t);
    if (p.kind == "CALL") return s * norm_cdf(d1) - k * disc * norm_cdf(d2);
    return k * disc * norm_cdf(-d2) - s * norm_cdf(-d1);
}

double position_pnl(const Position& p, int scenario) {
    const double new_price = p.under + kPriceFrac[scenario] * p.scan;
    const double new_vol = std::max(p.vol + kVolDir[scenario] * p.vol_shift, 0.01);
    const double base = bs_price(p, p.under, p.vol);
    const double shifted = bs_price(p, new_price, new_vol);
    return p.qty * p.mult * (shifted - base);
}

std::vector<std::string> split(const std::string& line, char delim) {
    std::vector<std::string> out;
    std::stringstream ss(line);
    std::string item;
    while (std::getline(ss, item, delim)) out.push_back(item);
    return out;
}

}  // namespace

int main(int argc, char** argv) {
    if (argc != 4) {
        std::cerr << "usage: margin_engine positions.tsv margins.tsv scenarios.tsv\n";
        return 2;
    }
    std::ifstream in(argv[1]);
    if (!in) {
        std::cerr << "cannot open positions file: " << argv[1] << "\n";
        return 2;
    }
    std::vector<Position> positions;
    std::string line;
    while (std::getline(in, line)) {
        if (line.empty() || line[0] == '#') continue;
        const auto f = split(line, '\t');
        if (f.size() != 12) {
            std::cerr << "bad line (want 12 tab fields): " << line << "\n";
            return 2;
        }
        Position p;
        p.group = f[0];
        p.symbol = f[1];
        p.kind = f[2];
        p.qty = std::stod(f[3]);
        p.under = std::stod(f[4]);
        p.strike = std::stod(f[5]);
        p.expiry = std::stod(f[6]);
        p.vol = std::stod(f[7]);
        p.rate = std::stod(f[8]);
        p.mult = std::stod(f[9]);
        p.scan = std::stod(f[10]);
        p.vol_shift = std::stod(f[11]);
        if (p.kind != "FUT" && p.kind != "CALL" && p.kind != "PUT") {
            std::cerr << "bad kind (want FUT/CALL/PUT): " << p.kind << "\n";
            return 2;
        }
        positions.push_back(p);
    }
    if (positions.empty()) {
        std::cerr << "no positions\n";
        return 2;
    }

    // Group positions, preserving first-seen order.
    std::map<std::string, std::vector<const Position*>> groups;
    std::vector<std::string> order;
    for (const auto& p : positions) {
        if (!groups.count(p.group)) order.push_back(p.group);
        groups[p.group].push_back(&p);
    }

    std::ofstream margins(argv[2]);
    std::ofstream scen(argv[3]);
    if (!margins || !scen) {
        std::cerr << "cannot open output files\n";
        return 2;
    }
    margins << std::fixed << std::setprecision(2);
    scen << std::fixed << std::setprecision(2);

    for (const auto& g : order) {
        const auto& ps = groups[g];
        double worst_pnl = 0.0;
        int worst_scen = 1;
        for (int s = 0; s < 16; ++s) {
            double pnl = 0.0;
            for (const Position* p : ps) pnl += position_pnl(*p, s);
            scen << g << '\t' << (s + 1) << '\t' << pnl << '\n';
            if (s == 0 || pnl < worst_pnl) {
                worst_pnl = pnl;
                worst_scen = s + 1;
            }
        }
        const double scanning_risk = std::max(-worst_pnl, 0.0);
        // Short option minimum: a quarter of the scanning range per short
        // option contract, a standard-style floor for naked short options.
        double som = 0.0;
        for (const Position* p : ps) {
            if ((p->kind == "CALL" || p->kind == "PUT") && p->qty < 0) {
                som += (-p->qty) * p->mult * 0.25 * p->scan;
            }
        }
        margins << g << '\t' << scanning_risk << '\t' << worst_scen << '\t' << som
                << '\n';
    }
    return 0;
}
