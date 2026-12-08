"""Demo: feedback text analysis for the Customer Analytics team.

Prints mean sentiment per health band and, for each theme, how many
customers mention it and their churn rate vs customers who do not.
"""
from customer_success import data
from customer_success import text_feedback as tf

if __name__ == "__main__":
    customers = data.generate()
    feedback = tf.generate_feedback(customers)
    print(f"{len(feedback)} comments from {len(customers)} customers")
    print("\nMean sentiment by health band:")
    for band, score in tf.sentiment_by_band(customers, feedback).items():
        print(f"  {band:<9} {score:+.3f}")
    print("\nTheme vs churn (churn = share not retained):")
    print(f"  {'theme':<12} {'n':>5} {'mentioning':>10} {'not':>8}")
    for row in tf.theme_churn_table(customers, feedback):
        print(
            f"  {row['theme']:<12} {row['customers_mentioning']:>5} "
            f"{row['churn_rate_mentioning']:>10.3f} "
            f"{row['churn_rate_not_mentioning']:>8.3f}"
        )
