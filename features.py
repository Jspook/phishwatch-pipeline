def host_features(host):
    length = len(host)
    vowels = sum(c in "aeiou" for c in host)
    return {
        "length": length,
        "digits": sum(c.isdigit() for c in host),
        "hyphens": host.count("-"),
        "vowel_ratio": vowels / length if length else 0.0,
    }

if __name__ == "__main__":
    print(host_features("google.com"))
    print(host_features("secure-login-update-0000.example.com"))  # made-up example
    print(host_features(""))
