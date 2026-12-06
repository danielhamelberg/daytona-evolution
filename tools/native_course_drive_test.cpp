#include "hw/model3/course_drive.h"

#include <cassert>
#include <limits>

using sm2::hw::model3::course_drive_inputs;

int main()
{
    constexpr double north = 3.141592653589793;
    const auto straight = course_drive_inputs(0, 20, north, 0.5);
    assert(straight && (*straight)[0] == 128 && (*straight)[1] == 255 && (*straight)[2] == 0);
    const auto fast = course_drive_inputs(0, 20, north, 1.4);
    assert(fast && (*fast)[1] == 0 && (*fast)[2] == 128);
    const auto left = course_drive_inputs(-4, 20, north, 0.8);
    const auto right = course_drive_inputs(4, 20, north, 0.8);
    assert(left && right && (*left)[0] > 128 && (*right)[0] < 128);
    assert((*course_drive_inputs(-20, 0, north, 0.5))[0] == 255);
    assert((*course_drive_inputs(20, 0, north, 0.5))[0] == 0);
    assert(!course_drive_inputs(0, 0, north, 0.5));
    const double invalid = std::numeric_limits<double>::quiet_NaN();
    assert(!course_drive_inputs(invalid, 20, north, 0.5));
    assert(!course_drive_inputs(0, invalid, north, 0.5));
    assert(!course_drive_inputs(0, 20, invalid, 0.5));
    assert(!course_drive_inputs(0, 20, north, invalid));
}
