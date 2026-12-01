"""Demo: autocomplete, search, geocoding, details and the reliability report."""

from places.service import PlacesService


def main():
    service = PlacesService()

    print("Autocomplete 'uni':")
    for place in service.autocomplete("uni"):
        print(f"  - {place.name} ({place.city})")

    print("\nSearch 'park' near Union Square:")
    for place, score in service.search("park", origin=(37.7880, -122.4074)):
        print(f"  - {place.name} ({place.city}) score={score}")

    print("\nGeocode '415 Mission St, San Francisco':")
    place, confidence = service.geocode("415 Mission St, San Francisco")
    print(f"  - {place.name}, confidence={confidence}")

    print("\nReverse geocode near Times Square (40.7580, -73.9855):")
    place, dist = service.reverse_geocode(40.7580, -73.9855)
    print(f"  - {place.name}, {dist:.3f} km away")

    print("\nPlace details plc-007:")
    print(f"  - {service.place_details('plc-007').name}")

    print("\nReliability report:")
    for key, value in service.reliability_report().items():
        print(f"  {key}: {value}")


if __name__ == "__main__":
    main()
