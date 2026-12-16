#include <algorithm>
#include <cmath>
#include <iostream>
#include <sstream>
#include <string>
using namespace std;

// 只读裁判固定输出中的数值。 Read numeric fields of the referee's compact JSON.
double number(const string& line, const string& key) {
    string marker = "\"" + key + "\":";
    return stod(line.substr(line.find(marker) + marker.size()));
}
int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    string line;
    double line_offset = 0;
    while (getline(cin, line)) {
        auto begin = line.find("\"limits\":[") + 10;
        auto values = line.substr(begin, line.find(']', begin) - begin);
        replace(values.begin(), values.end(), ',', ' ');
        istringstream input(values);
        double v = number(line, "v"), stride = number(line, "stride");
        double target = 96, limit;
        for (int j = 0; input >> limit; ++j) {
            double space = max(0., j * stride - 13.);
            target = min(target, sqrt(pow(.95 * limit, 2) + 54 * space));
        }
        double left = number(line, "left");
        if (line.find("\"traffic_speed\":")!=string::npos) {
            if (number(line,"turn")==0) line_offset=left;
            left=line_offset;
            target = min(target,number(line,"traffic_speed"));
        } else {
            double room = max(0., number(line,"halfWidth") - 1.1);
            left = clamp(left, -room, room);
        }
        if (line.find("\"mandatory\":")!=string::npos) {
            double d=number(line,"entry_distance");
            if (line.find("\"merge\":")!=string::npos && line.find("\"geometry\":")==string::npos) {
                double mix=number(line,"merge");
                if(line.find("\"blocked\":true")!=string::npos) mix=0;
                left += (number(line,"target_left")-left)*(1-mix);
            } else if ((number(line,"mandatory") || number(line,"requested")) && d>0 && d<300) {
                double u=clamp((120-d)/105.,0.,1.);
                if(line.find("\"blocked\":true")==string::npos)
                    left += (number(line,"target_left")-left)*u*u*u*(10-15*u+6*u*u);
                target=min(target,sqrt(pow(number(line,"transit")-.3,2)+28*number(line,"brake_grip")*max(0.,d-6)));
            }
        }
        // Match only our own order in the compact give_back array.
        auto orders = line.find("\"give_back\":[{");
        if (orders != string::npos) {
            string seat = "\"seat\":" + to_string(int(number(line, "seat"))) + ",";
            if (line.find(seat, orders) < line.find(']', orders))
                target = min(target, max(5., v - 1.));
        }
        int boost = (target > v + 15 && v < 62);
        cout << target << ' ' << left << ' ' << boost;
        if (line.find("\"total_laps\":") != string::npos) {
            int pit = number(line,"turn")==0 ? 2 :
                (number(line,"stops")==0 && number(line,"lap")>=.44*number(line,"total_laps") ? 3 : 0);
            cout << ' ' << pit;
        }
        cout << endl;
    }
}
